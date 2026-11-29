// Niches tab + per-niche visitors (overlay v3.3).
import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { FakeKV, assets, fakeWorld } from "./fakes.mjs";
import { parseNichesText, setEnabledInText, nicheHost } from "../src/niches.js";
import { nicheVisitors } from "../src/analytics.js";

const PASS = "correct horse battery staple";
const mkEnv = () => ({ KV: new FakeKV(), ASSETS: assets, SESSION_SECRET: "s".repeat(48), DASHBOARD_PASSWORD: PASS, GH_TOKEN: "ghp_secret_token_value", BRAIN_REPO: "me/newsbot-brain", ENGINE_REPO: "me/newsbot-engine" });
const H = { "X-Requested-With": "newsbot", "Content-Type": "application/json" };
const call = (env, path, { method = "GET", body, cookie, headers = {} } = {}) =>
  worker.fetch(new Request("https://dash.example" + path, { method, headers: { ...(method === "GET" ? {} : H), ...(cookie ? { Cookie: cookie } : {}), "CF-Connecting-IP": "1.2.3.4", ...headers }, body: body === undefined ? undefined : JSON.stringify(body) }), env);
const login = async (env) => {
  const r = await call(env, "/api/login", { method: "POST", body: { password: PASS } });
  assert.equal(r.status, 200, await r.clone().text());
  return r.headers.get("set-cookie").split(";")[0];
};
const j = (r) => r.json();

const SAMPLE = `brain_mode: separate
owner: OWNER
niches:
- id: tech-gadgets
  name_en: Tech & Gadgets
  name_bn: টেক ও গ্যাজেট
  launch_week: 1
  enabled: true
  pages_project: byteloom-tech-gadgets
  brain_repo: OWNER/byteloom-brain-tech-gadgets
  base_url: https://byteloom-tech-gadgets.pages.dev
- id: gaming
  name_en: Gaming
  name_bn: গেমিং
  launch_week: 10
  enabled: false
  pages_project: byteloom-gaming
  brain_repo: OWNER/byteloom-brain-gaming
  base_url: https://byteloom-gaming.pages.dev
`;

// fakeWorld() fakes the BRAIN repo; the engine repo's niches.yaml is faked here.
function engineWorld() {
  const w = fakeWorld();
  let text = SAMPLE, sha = "e1";
  const real = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    const u = new URL(url), p = u.pathname, m = init.method || "GET";
    if (u.host === "api.github.com" && p === "/repos/me/newsbot-engine/contents/niches.yaml") {
      if (m === "GET") return new Response(JSON.stringify({ type: "file", path: "niches.yaml", sha, size: text.length, content: Buffer.from(text).toString("base64") }), { status: 200 });
      if (m === "PUT") {
        const body = JSON.parse(init.body);
        if (body.sha !== sha) return new Response(JSON.stringify({}), { status: 409 });
        text = Buffer.from(body.content, "base64").toString("utf8");
        sha = "e" + (Number(sha.slice(1)) + 1);
        w.commits.push({ message: body.message, paths: ["niches.yaml"] });
        return new Response(JSON.stringify({ content: { sha } }), { status: 200 });
      }
    }
    return real(url, init);
  };
  return { w, get text() { return text; } };
}

test("parseNichesText: id, names, launch week, enabled, pages project, brain repo, base_url", () => {
  const n = parseNichesText(SAMPLE);
  assert.equal(n.length, 2);
  assert.deepEqual(n[0], { id: "tech-gadgets", enabled: true, launch_week: 1, name_en: "Tech & Gadgets", name_bn: "টেক ও গ্যাজেট", pages_project: "byteloom-tech-gadgets", brain_repo: "OWNER/byteloom-brain-tech-gadgets", base_url: "https://byteloom-tech-gadgets.pages.dev" });
  assert.equal(n[1].enabled, false);
  assert.equal(n[1].base_url, "https://byteloom-gaming.pages.dev");
  assert.deepEqual(parseNichesText(""), []);
});

test("setEnabledInText: flips only the named niche, refuses unknown ids", () => {
  const on = setEnabledInText(SAMPLE, "gaming", true);
  assert.match(on, /- id: gaming\n(?:.*\n)*?  enabled: true\n/);
  assert.match(on, /- id: tech-gadgets\n(?:.*\n)*?  enabled: true\n/);
  const off = setEnabledInText(SAMPLE, "tech-gadgets", false);
  assert.match(off, /- id: tech-gadgets\n(?:.*\n)*?  enabled: false\n/);
  assert.match(off, /- id: gaming\n(?:.*\n)*?  enabled: false\n/);
  assert.throws(() => setEnabledInText(SAMPLE, "nope", true), /not found/);
});

test("nicheHost: from base_url, falls back to the pages project, never hardcoded", () => {
  assert.equal(nicheHost({ id: "gaming", base_url: "https://byteloom-gaming.pages.dev" }), "byteloom-gaming.pages.dev");
  assert.equal(nicheHost({ id: "gaming", pages_project: "byteloom-gaming" }), "byteloom-gaming.pages.dev");
  assert.equal(nicheHost({ id: "gaming" }), "byteloom-gaming.pages.dev");
  assert.equal(nicheHost({ id: "gaming", base_url: "https://tech.example.com/" }), "tech.example.com");
});

test("GET /api/niches: lists the registry; login required", async () => {
  const env = mkEnv(); engineWorld();
  assert.equal((await call(env, "/api/niches")).status, 401);
  const cookie = await login(env);
  const d = await j(await call(env, "/api/niches", { cookie }));
  assert.equal(d.niches.length, 2);
  assert.equal(d.niches[0].name_en, "Tech & Gadgets");
  assert.equal(d.niches[0].enabled, true);
  assert.equal(d.niches[1].brain_repo, "OWNER/byteloom-brain-gaming");
});

test("POST /api/niches/toggle: enable commits, dispatches enable-niche, is audit-logged; disable dispatches nothing", async () => {
  const env = mkEnv(); const ew = engineWorld(); const w = ew.w;
  const cookie = await login(env);
  const r = await j(await call(env, "/api/niches/toggle", { method: "POST", cookie, body: { id: "gaming", enabled: true } }));
  assert.equal(r.enabled, true);
  assert.equal(r.enableWorkflow, "dispatched");
  assert.match(ew.text, /- id: gaming\n(?:.*\n)*?  enabled: true\n/);
  assert.equal(w.dispatches.at(-1).workflow, "enable-niche");
  assert.deepEqual(w.dispatches.at(-1).body.inputs, { niche: "gaming", mode: "auto" });
  assert.match(w.commits.at(-1).message, /^dashboard: enable niche gaming$/);
  const au = await j(await call(env, "/api/audit", { cookie }));
  assert.ok(au.items.some((x) => x.action === "niche enable" && x.detail.includes("gaming")));
  const off = await j(await call(env, "/api/niches/toggle", { method: "POST", cookie, body: { id: "tech-gadgets", enabled: false } }));
  assert.equal(off.enabled, false);
  assert.equal(off.enableWorkflow, "not-dispatched");
  assert.equal(w.dispatches.filter((x) => x.workflow === "enable-niche").length, 1);
  assert.equal((await call(env, "/api/niches/toggle", { method: "POST", cookie, body: { id: "nope", enabled: true } })).status, 400);
  assert.equal((await call(env, "/api/niches/toggle", { method: "POST", cookie, body: { id: "gaming", enabled: "yes" } })).status, 400);
});

test("GET /api/niches/visitors: no Cloudflare token, no data — same rule as the news visitors", async () => {
  const env = mkEnv(); engineWorld();
  const cookie = await login(env);
  assert.deepEqual(await j(await call(env, "/api/niches/visitors", { cookie })), { configured: false, why: "token" });
  assert.equal((await call(env, "/api/niches/visitors?days=9", { cookie })).status, 400);
});

test("nicheVisitors: per-niche visits from the Cloudflare API, hosts from niches.yaml", async () => {
  const env = { ...mkEnv(), CF_ANALYTICS_TOKEN: "tok", CF_ACCOUNT_ID: "a".repeat(32) };
  engineWorld();
  const f = async (url, init) => {
    const J = (o) => new Response(JSON.stringify(o), { status: 200 });
    if (String(url).includes("/rum/site_info/list")) return J({ success: true, result: [
      { site_tag: "T1", ruleset: { zone_name: "byteloom-tech-gadgets.pages.dev" } },
      { site_tag: "T2", ruleset: { zone_name: "byteloom-gaming.pages.dev" } },
    ] });
    return J({ success: true, data: { viewer: { accounts: [{ daily: [
      { count: 10, sum: { visits: 4 }, dimensions: { date: "2026-11-08", siteTag: "T1" } },
      { count: 3, sum: { visits: 2 }, dimensions: { date: "2026-11-08", siteTag: "T2" } },
    ], pages: [
      { count: 7, dimensions: { requestPath: "/a/", siteTag: "T1" } },
    ] }] } } });
  };
  const r = await nicheVisitors(env, 7, f);
  assert.equal(r.configured, true);
  assert.equal(r.niches.length, 2);
  assert.equal(r.niches[0].host, "byteloom-tech-gadgets.pages.dev");
  assert.equal(r.niches[0].visits, 4);
  assert.equal(r.niches[0].views, 10);
  assert.equal(r.niches[0].pages[0].path, "/a/");
  assert.equal(r.niches[1].visits, 2);
  assert.equal(r.niches[1].enabled, false);
  assert.deepEqual(r.total, { visits: 6, views: 13 });
  assert.deepEqual(r.missing, []);
  assert.equal((await nicheVisitors({ ...env, CF_ANALYTICS_TOKEN: "" }, 7, f)).configured, false);
  await assert.rejects(() => nicheVisitors(env, 9, f), /days/);
});
