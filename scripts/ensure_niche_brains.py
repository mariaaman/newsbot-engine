#!/usr/bin/env python3
"""Make sure every ENABLED niche has a created + seeded private brain repo (self-heal for hourly-niches).

A niche counts as seeded when its brain repo has config/newsbot.yaml. Missing/unseeded -> scripts/setup_niche.py --auto
(creates the private repo if needed and seeds it from brain-template/niches/<id>/; never overwrites existing config).
Anything unexpected (bad token, API down) is reported and skipped: this script never fails the workflow and never
touches a repo whose state it could not read. Prints niche ids and status words only, never a token.
Needs: GH_REPO_CREATE_TOKEN in the environment. Stdlib + PyYAML only.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from newsbot.niches import brain_repo_for, enabled_niches, load_registry, validate  # noqa: E402


def _http_status(token: str, url: str) -> int:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                               "User-Agent": "byteloom-ensure-brains"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0


def is_seeded(repo: str, token: str, http=_http_status):
    """True = config/newsbot.yaml exists, False = repo or file missing (404), None = could not tell (do not touch)."""
    code = http(token, f"https://api.github.com/repos/{repo}/contents/config/newsbot.yaml")
    if code == 200:
        return True
    if code == 404:
        return False
    return None


def _setup_niche_main(argv):
    spec = importlib.util.spec_from_file_location("setup_niche", ROOT / "scripts" / "setup_niche.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.main(argv)


def ensure(registry: dict, token: str, http=_http_status, seed=_setup_niche_main) -> dict:
    """Returns {niche_id: 'ok' | 'seeded' | 'seed-failed' | 'unknown'}."""
    result = {}
    for n in enabled_niches(registry):
        nid, repo = n["id"], brain_repo_for(n, registry)
        state = is_seeded(repo, token, http)
        if state is True:
            result[nid] = "ok"
        elif state is None:
            result[nid] = "unknown"
        else:
            try:
                rc = seed(["--niche", nid, "--auto"])
            except Exception as e:                      # never let one niche stop the others (type only: logs are public)
                print(f"niche {nid} seed error {type(e).__name__}")
                rc = 1
            result[nid] = "seeded" if rc == 0 and is_seeded(repo, token, http) is not False else "seed-failed"
    return result


def main() -> int:
    token = os.environ.get("GH_REPO_CREATE_TOKEN", "")
    try:
        registry = load_registry()
        if registry is None:
            print("no niches.yaml: nothing to do")
            return 0
        validate(registry)
    except (ValueError, OSError) as e:
        print(f"niches registry problem: {type(e).__name__}")
        return 0
    if not token:
        print("GH_REPO_CREATE_TOKEN is not set: cannot create or check niche brain repos (niches already seeded still run)")
        return 0
    for nid, status in ensure(registry, token).items():
        print(f"niche {nid}: {status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
