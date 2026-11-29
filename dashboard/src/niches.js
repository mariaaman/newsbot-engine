// Niche toggles. NEW file (overlay).
// IMPORTANT: niches.yaml lives in the ENGINE repo, not the brain repo, so the
// dashboard's settings writeRaw() path (brain only, RAW_OK) must NOT be used
// for it. These functions talk to the engine repo directly via gh() from ghlib.js
// (which returns {status, json} — not a Response) and b64utf8 for decoding.
// Toggle flow: read engine niches.yaml -> flip one niche's `enabled:` line ->
// commit to engine main -> dispatch enable-niche.yml (on enable). The next
// hourly-niches run picks the niche up automatically; a disabled niche gets no matrix job.
import { gh, b64utf8 } from "./ghlib.js";
import { repos, dispatch } from "./github.js";
import { HttpError, must } from "./util.js";

const PATH = "niches.yaml";
const encPath = (p) => p.split("/").map(encodeURIComponent).join("/");

function b64(text) {
  const bytes = new TextEncoder().encode(text);
  let s = "";
  for (let i = 0; i < bytes.length; i += 8192) s += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(s);
}

async function getEngineFile(env, path) {
  const { engine, eb } = repos(env);
  const res = await gh(env, `/repos/${engine}/contents/${encPath(path)}?ref=${encodeURIComponent(eb)}`);
  if (res.status === 404) return null;
  if (res.status !== 200) throw new HttpError(502, `GitHub answered ${res.status}`, { github: res.status });
  const j = res.json;
  return { text: b64utf8(j.content || ""), sha: j.sha, size: j.size };
}

export { getEngineFile };

/** Host for a niche, derived from its base_url (never hardcoded): byteloom-<id>.pages.dev. */
export function nicheHost(n) {
  try { const h = new URL(n.base_url || "").hostname.toLowerCase(); if (/^[a-z0-9.-]+$/.test(h)) return h; } catch { /* fall through */ }
  return `${(n.pages_project || `byteloom-${n.id}`).toLowerCase()}.pages.dev`;
}

async function putEngineFile(env, path, text, sha, message) {
  const { engine, eb } = repos(env);
  const res = await gh(env, `/repos/${engine}/contents/${encPath(path)}`, {
    method: "PUT",
    body: JSON.stringify({ message, content: b64(text), branch: eb, ...(sha ? { sha } : {}) }),
  });
  if (res.status === 409 || res.status === 422) throw new HttpError(409, "The file changed meanwhile. Reload and try again.");
  if (res.status !== 200 && res.status !== 201) throw new HttpError(502, `GitHub answered ${res.status}`, { github: res.status });
  return res.json.content.sha;
}

// Flip exactly the `enabled:` line that belongs to `- id: <nicheId>`.
// A full YAML edit (yamledit.js) would be nicer; this line edit is deliberate
// and minimal because niches.yaml has one `enabled:` per niche block and the
// value is only true/false. It refuses to run when the shape is unexpected.
export function setEnabledInText(text, nicheId, enabled) {
  const lines = String(text).split("\n");
  let inBlock = false, changed = false;
  for (let i = 0; i < lines.length; i++) {
    const idMatch = /^- id:\s*(\S+)\s*$/.exec(lines[i]);
    if (idMatch) inBlock = idMatch[1] === nicheId;
    else if (/^- id:/.test(lines[i])) inBlock = false;
    if (inBlock) {
      const m = /^(\s*enabled:\s*)(true|false)\s*$/.exec(lines[i]);
      if (m) { lines[i] = m[1] + (enabled ? "true" : "false"); changed = true; break; }
    }
  }
  if (!changed) throw new HttpError(400, `niche ${nicheId} not found or has no enabled flag`);
  return lines.join("\n");
}

export function parseNichesText(text) {
  const niches = [];
  let cur = null;
  const scalar = (line, key) => {
    const m = new RegExp(`^\\s*${key}:\\s*(.+?)\\s*$`).exec(line);
    if (!m) return null;
    const v = m[1].trim();
    return (v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'")) ? v.slice(1, -1) : v;
  };
  for (const line of String(text || "").split("\n")) {
    const id = /^- id:\s*(\S+)/.exec(line);
    if (id) { cur = { id: id[1], enabled: false }; niches.push(cur); continue; }
    if (cur) {
      const en = /^\s*enabled:\s*(true|false)/.exec(line);
      if (en) cur.enabled = en[1] === "true";
      const wk = /^\s*launch_week:\s*(\d+)/.exec(line);
      if (wk) cur.launch_week = Number(wk[1]);
      for (const k of ["name_en", "name_bn", "pages_project", "brain_repo", "base_url"]) {
        const v = scalar(line, k);
        if (v !== null) cur[k] = v;
      }
    }
  }
  return niches;
}

export async function listNiches(env) {
  const f = await getEngineFile(env, PATH);
  if (!f) throw new HttpError(404, "niches.yaml not found in the engine repo");
  return { niches: parseNichesText(f.text), sha: f.sha };
}

export async function setNicheEnabled(env, nicheId, enabled) {
  must(typeof nicheId === "string" && /^[a-z0-9][a-z0-9-]{0,57}$/.test(nicheId), 400, "bad niche id");
  must(typeof enabled === "boolean", 400, "enabled must be true/false");
  const f = await getEngineFile(env, PATH);
  if (!f) throw new HttpError(404, "niches.yaml not found in the engine repo");
  const text = setEnabledInText(f.text, nicheId, enabled);
  const sha = await putEngineFile(env, PATH, text, f.sha,
    `dashboard: ${enabled ? "enable" : "disable"} niche ${nicheId}`);
  // Enabling is the ONLY action: dispatch enable-niche.yml, which creates
  // the niche's OWN brain repo OWNER/byteloom-brain-<id> (GH_REPO_CREATE_TOKEN),
  // seeds it, creates the Pages project if missing (setup_check.py /
  // deploy_sites.py) and deploys to <project>.pages.dev.
  // Disabling needs no workflow — hourly-niches simply gives it no job.
  let enableWorkflow = "not-dispatched";
  if (enabled) {
    try {
      await dispatch(env, "enable-niche", { niche: nicheId, mode: "auto" });
      enableWorkflow = "dispatched";
    } catch (e) {
      // The toggle is already committed; the workflow can be run by hand
      // from Actions > enable-niche. Never hide the failure.
      enableWorkflow = `dispatch-failed: ${e && e.message ? e.message : String(e)}`;
    }
  }
  return { id: nicheId, enabled, sha, enableWorkflow };
}
