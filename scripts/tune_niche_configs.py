#!/usr/bin/env python3
"""One-time, idempotent tune of niche brain configs to the settings the main site publishes with.

Why: every niche template shipped min_independent_sources 3 + scoring.threshold 0.6 + breadth_norm 6 (+ 2h velocity window).
Real runs showed ~250 stories per run and 0 published ("too_few_trusted_sources" / "below_threshold"): a story needs 3 trusted
organisations AND a score the formula almost never reaches. The main site uses 2 organisations, threshold 0.45, breadth_norm 4,
velocity window 3h and publishes. This script moves niche brains to those values.

Only values that are STILL the old template defaults are changed, and a `# tuned-v1` marker line is added, so hand edits are
respected and it never runs twice. Brains are edited through the GitHub contents API (no clone). Needs GH_REPO_CREATE_TOKEN.
Prints niche ids and status words only. Never fails the workflow.
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from newsbot.niches import brain_repo_for, enabled_niches, load_registry, validate  # noqa: E402

MARKER = "# tuned-v1"
MARKER_LINE = (f"{MARKER}: scoring aligned with the main site (2 independent sources, score threshold 0.45, breadth_norm 4, "
               "3h velocity window). Edit freely: it is never re-applied.")


def tune_text(text: str) -> tuple[str, list[str]]:
    """Returns (new_text, changes). No change (or already tuned) -> (text, [])."""
    if MARKER in text:
        return text, []
    out, changes, section = [], [], None
    for line in text.split("\n"):
        m = re.match(r"^([A-Za-z_]+):\s*(#.*)?$", line)
        if m:
            section = m.group(1)
        e = re.match(r"^(\s+)(min_independent_sources|threshold|breadth_norm):\s*([0-9.]+)(\s*(?:#.*)?)$", line)
        if e and ((section == "limits" and e.group(2) == "min_independent_sources")
                  or (section == "scoring" and e.group(2) in ("threshold", "breadth_norm"))):
            old = {"min_independent_sources": "3", "threshold": "0.6", "breadth_norm": "6"}[e.group(2)]
            new = {"min_independent_sources": "2", "threshold": "0.45", "breadth_norm": "4"}[e.group(2)]
            if e.group(3) == old:
                line = f"{e.group(1)}{e.group(2)}: {new}{e.group(4)}"
                changes.append(f"{e.group(2)} {old}->{new}")
                out.append(line)
                if e.group(2) == "threshold" and not re.search(r"^\s+velocity_window_hours:", text, re.M):
                    out.append(f"{e.group(1)}velocity_window_hours: 3")
                    changes.append("velocity_window_hours ->3")
                continue
        out.append(line)
    if not changes:
        return text, []
    return MARKER_LINE + "\n" + "\n".join(out), changes


def _api(token: str, method: str, url: str, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "byteloom-tune",
        "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, {}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return 0, {}


def tune_brain(repo: str, token: str, api=_api) -> str:
    url = f"https://api.github.com/repos/{repo}/contents/config/newsbot.yaml"
    code, data = api(token, "GET", url)
    if code != 200 or "content" not in data:
        return "skipped"                                   # no brain yet / API trouble: touch nothing
    text = base64.b64decode(data["content"]).decode("utf-8")
    new, changes = tune_text(text)
    if not changes:
        return "ok"
    code, _ = api(token, "PUT", url, {"message": "tune: align scoring with the main site (2 sources, threshold 0.45)",
                                      "content": base64.b64encode(new.encode("utf-8")).decode(), "sha": data["sha"],
                                      "branch": "main"})
    return "tuned" if code in (200, 201) else "tune-failed"


def main() -> int:
    token = os.environ.get("GH_REPO_CREATE_TOKEN", "")
    try:
        registry = load_registry()
        if registry is None:
            return 0
        validate(registry)
    except (ValueError, OSError) as e:
        print(f"niches registry problem: {type(e).__name__}")
        return 0
    if not token:
        print("GH_REPO_CREATE_TOKEN is not set: cannot tune niche configs")
        return 0
    for n in enabled_niches(registry):
        print(f"niche {n['id']}: {tune_brain(brain_repo_for(n, registry), token)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
