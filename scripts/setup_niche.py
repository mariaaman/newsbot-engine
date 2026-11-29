#!/usr/bin/env python3
"""One-time enable for ONE niche — separate-brain DEFAULT (v3).

Usage:
  python scripts/setup_niche.py --niche tech-gadgets --auto [--dry-run]
  python scripts/setup_niche.py --niche tech-gadgets --auto --shared [--dry-run]
  python scripts/setup_niche.py --niche tech-gadgets --auto --org [--dry-run]

Default (--auto, no --shared):
  1. Requires GH_REPO_CREATE_TOKEN (classic PAT, scope `repo`).
     Missing -> FAIL exit 3, naming the secret. No fake success.
  2. Checks if OWNER/byteloom-brain-<id> exists (GET /repos/<owner>/<repo>).
  3. If missing, creates it PRIVATE:
     - user account: POST /user/repos  {"name": "byteloom-brain-<id>", "private": true}
     - org account:  POST /orgs/<org>/repos (use --org)
  4. Clones the new repo to --brain-dir (default ./brain-<id>), seeds it from
     brain-template/niches/<id>/ via seed_niche_brain.py --mode separate,
     commits + pushes the initial commit.
  5. Then the usual auto path: setup_check (Pages project auto-create),
     dry-run, real run, Hugo build, deploy — done by enable-niche.yml;
     locally this script only seeds + prints the next steps.

--shared: old shared-brain path (niches/<id>/ in the existing shared brain),
  no GH_REPO_CREATE_TOKEN needed.
--dry-run: prints exactly what would be created (repo name, visibility,
  files) and exits 0 without calling GitHub. Never prints secrets.
Exit 0 = ready/plan, 2 = bad args/registry, 3 = check failed / token missing.
"""
from __future__ import annotations
import argparse, json, os, subprocess, sys, urllib.request, urllib.error
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from newsbot.niches import load_registry, niche_for_id, validate, brain_repo_for, registry_owner  # noqa: E402

def gh_api(token, method, url, payload=None):
    req = urllib.request.Request(url, method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json", "User-Agent": "byteloom-setup-niche"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try: body = json.loads(e.read() or b"{}")
        except Exception: body = {}
        return e.code, body

def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--niche", required=True)
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--shared", action="store_true", help="shared-brain fallback (no repo creation)")
    ap.add_argument("--separate-brain", action="store_true", help="alias for default separate mode")
    ap.add_argument("--org", action="store_true", help="owner is a GitHub org: POST /orgs/<org>/repos")
    ap.add_argument("--owner", default=None, help="GitHub user/org, default from niches.yaml owner:")
    ap.add_argument("--brain-dir", default=None, help="local checkout dir for the new brain repo")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    try:
        registry = load_registry(); validate(registry)
    except (ValueError, FileNotFoundError) as e:
        print(f"FAIL niches registry: {e}"); return 2
    n = niche_for_id(registry, a.niche)
    if n is None:
        print(f"FAIL unknown niche id={a.niche}"); return 2
    mode = "shared" if a.shared else "separate"
    owner = a.owner or registry_owner(registry) or "OWNER"
    repo_full = brain_repo_for(n, registry) if mode == "separate" else registry.get("shared_brain_repo", "")
    # owner override: rebuild repo name with the given owner
    if mode == "separate" and a.owner:
        repo_full = f"{owner}/byteloom-brain-{a.niche}"
    project = n["pages_project"]
    print(f"niche={a.niche} enabled={n['enabled']} launch_week={n['launch_week']}")
    print(f"brain_mode={mode} brain_repo={repo_full} pages_project={project} base_url=https://{project}.pages.dev (auto, custom domain optional)")
    if mode == "shared":
        print("SHARED fallback: seed niches/<id>/ into the existing shared brain — no repo creation, no GH_REPO_CREATE_TOKEN needed.")
        if a.dry_run:
            print("DRY-RUN plan only. Nothing was created, no secret was printed."); return 0
        if a.auto:
            root = Path(__file__).resolve().parent.parent
            r = subprocess.run([sys.executable, str(root/"scripts"/"seed_niche_brain.py"), "--niche", a.niche, "--brain", os.environ.get("NEWSBOT_BRAIN_DIR", "brain"), "--mode", "shared"], check=False)
            return 0 if r.returncode == 0 else 3
        print("Next: enable the niche (dashboard toggle dispatches enable-niche.yml)."); return 0
    # separate mode
    tok = os.environ.get("GH_REPO_CREATE_TOKEN", "")
    if not tok:
        print("FAIL separate-brain needs GH_REPO_CREATE_TOKEN (classic PAT, scope `repo`). "
              "Add it as an engine-repo secret named exactly GH_REPO_CREATE_TOKEN — see TOKEN-GUIDE-BN.md. "
              "Fine-grained BRAIN_REPO_TOKEN cannot create repos. Use --shared instead, or add that token and re-run.")
        return 3
    repo_name = repo_full.split("/", 1)[1]
    create_url = f"https://api.github.com/orgs/{owner}/repos" if a.org else "https://api.github.com/user/repos"
    check_url = f"https://api.github.com/repos/{repo_full}"
    print(f"PLAN create repo: {repo_full} visibility=private via {'POST '+create_url if a.org else 'POST /user/repos'}")
    print(f"PLAN seed from: brain-template/niches/{a.niche}/ (config, llm, sources, prompts, content, state)")
    print(f"PLAN then: setup_check (Pages project auto-create) -> dry-run -> real run -> Hugo build -> wrangler deploy to https://{project}.pages.dev")
    print("PLAN per-niche brain access after creation: hourly/enable workflows use GH_REPO_CREATE_TOKEN for checkout + brain commits on this repo (see TOKEN-GUIDE-BN.md for the trade-off).")
    if a.dry_run:
        print("DRY-RUN plan only. Nothing was created, no GitHub call was made, no secret was printed."); return 0
    # live path (only when --auto and not --dry-run)
    if not a.auto:
        print("Next: run with --auto to create + seed, or enable from the dashboard (enable-niche.yml does this)."); return 0
    status, _ = gh_api(tok, "GET", check_url)
    if status == 200:
        print(f"repo exists: {repo_full} — will seed it, not recreate it.")
    elif status == 404:
        status2, body = gh_api(tok, "POST", create_url, {"name": repo_name, "private": True, "description": f"NewsBot brain for niche {a.niche} (auto-created on enable)"})
        if status2 not in (201, 202):
            print(f"FAIL repo creation failed status={status2} message={body.get('message','')} — check GH_REPO_CREATE_TOKEN scope `repo` and owner."); return 3
        print(f"repo created: {repo_full} (private)")
    else:
        print(f"FAIL repo check failed status={status} — check GH_REPO_CREATE_TOKEN."); return 3
    brain_dir = Path(a.brain_dir) if a.brain_dir else Path.cwd() / f"brain-{a.niche}"
    if not (brain_dir / ".git").exists():
        clone_url = f"https://x-access-token:{tok}@github.com/{repo_full}.git"
        r = subprocess.run(["git", "clone", clone_url, str(brain_dir)], check=False, capture_output=True, text=True)
        if r.returncode != 0:
            print("FAIL git clone of new brain repo failed (token / repo name). Check GH_REPO_CREATE_TOKEN."); return 3
    root = Path(__file__).resolve().parent.parent
    r = subprocess.run([sys.executable, str(root/"scripts"/"seed_niche_brain.py"), "--niche", a.niche, "--brain", str(brain_dir), "--mode", "separate"], check=False)
    if r.returncode != 0:
        print("FAIL seed failed (see above)"); return 3
    r = subprocess.run(["git", "-C", str(brain_dir), "add", "-A"], check=False)
    r = subprocess.run(["git", "-C", str(brain_dir), "diff", "--cached", "--quiet"], check=False)
    if r.returncode != 0:
        subprocess.run(["git", "-C", str(brain_dir), "-c", "user.name=newsbot", "-c", "user.email=newsbot@users.noreply.github.com", "commit", "-q", "-m", f"newsbot: seed niche {a.niche}"], check=False)
        subprocess.run(["git", "-C", str(brain_dir), "push", "-q", "origin", "HEAD:main"], check=False)
        print("Seed committed + pushed to new brain repo.")
    else:
        print("Seed: already present, nothing to commit.")
    print("Next: setup_check + dry-run + real run + deploy — enable-niche.yml does this after creation.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
