#!/usr/bin/env python3
"""Repair the prompts of niche brains that were seeded with the old (broken) seeder. Idempotent, edits through the GitHub API.

Bug: the old seeder REPLACED prompts/write_en.md and prompts/write_bn.md with the niche rules memo (no JSON output format), so every
English and Bengali draft failed with SchemaError; es/fr/hi used a weak generic prompt and failed the QA gates (min_words,
confirmed_without_support, quote_not_in_sources). The main site's tested prompts are now the engine template.

A prompt file of a brain is rewritten only when it is MISSING, BROKEN (no "body_markdown" for writer prompts) or still the stock
template version 1. A hand-edited or already upgraded prompt is left alone. Writer prompts get the niche's rules added as notes.
Needs GH_REPO_CREATE_TOKEN. Prints niche ids and counts only. Never fails the workflow.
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
from newsbot.niches import (WRITER_PROMPTS, brain_repo_for, compose_writer_prompt, enabled_niches,  # noqa: E402
                            load_registry, validate)

UPGRADE_ONLY = ("extract.md", "verify.md")                 # stock v1 -> tested version; never created from nothing
_V1 = re.compile(r"^\s*<!--\s*version:\s*1\s*-->")


def needs_repair(name: str, current: str | None, wanted: str | None = None) -> bool:
    if current is None:
        return name in WRITER_PROMPTS                       # missing writer prompt: create it (extract/verify always exist)
    if wanted is not None and current == wanted:
        return False                                        # already the tested text: nothing to do (stops rewrite loops)
    if name in WRITER_PROMPTS and "body_markdown" not in current:
        return True                                         # the broken overlay
    return bool(_V1.match(current))                         # stock v1 template


def wanted_text(name: str, niche_id: str, root: Path = ROOT) -> str:
    base = (root / "brain-template" / "prompts" / name).read_text(encoding="utf-8")
    if name in WRITER_PROMPTS:
        wm = root / "brain-template" / "niches" / niche_id / "prompts" / "write.md"
        if wm.is_file():
            base = compose_writer_prompt(base, wm.read_text(encoding="utf-8"))
    return base


def _api(token: str, method: str, url: str, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "byteloom-repair-prompts",
        "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, {}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return 0, {}


def repair_brain(niche_id: str, repo: str, token: str, api=_api, root: Path = ROOT) -> dict:
    counts = {"fixed": 0, "ok": 0, "failed": 0, "skipped": 0}
    probe, _ = api(token, "GET", f"https://api.github.com/repos/{repo}/contents/config/newsbot.yaml")
    if probe != 200:
        counts["skipped"] += 1                              # no seeded brain yet: the seeder will use the new template
        return counts
    for name in WRITER_PROMPTS + UPGRADE_ONLY:
        url = f"https://api.github.com/repos/{repo}/contents/prompts/{name}"
        code, data = api(token, "GET", url)
        if code == 404:
            current, sha = None, None
        elif code == 200 and "content" in data:
            current, sha = base64.b64decode(data["content"]).decode("utf-8"), data.get("sha")
        else:
            counts["skipped"] += 1
            continue
        wanted = wanted_text(name, niche_id, root)
        if not needs_repair(name, current, wanted):
            counts["ok"] += 1
            continue
        body = {"message": f"repair prompt {name}: restore the writer output format (tested template)",
                "content": base64.b64encode(wanted.encode("utf-8")).decode(), "branch": "main"}
        if sha:
            body["sha"] = sha
        code, _ = api(token, "PUT", url, body)
        counts["fixed" if code in (200, 201) else "failed"] += 1
    return counts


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
        print("GH_REPO_CREATE_TOKEN is not set: cannot repair niche prompts")
        return 0
    for n in enabled_niches(registry):
        c = repair_brain(n["id"], brain_repo_for(n, registry), token)
        print(f"niche {n['id']}: fixed={c['fixed']} ok={c['ok']} failed={c['failed']} skipped={c['skipped']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
