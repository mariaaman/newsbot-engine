#!/usr/bin/env python3
"""Append extra trusted English feeds (brain-template/niche-extra-feeds.yaml) to the niche brains' config/sources.en.yaml, once.

Why: a story needs two independent trusted organisations; the niche templates shipped with only 8-10 feeds (the main site has 35),
so most stories were covered by one outlet inside the window. Idempotent: a `# feeds-topup-v1` marker line is written at the end and
nothing is added again (so feeds you remove stay removed); feeds already present (same URL) are not duplicated. Only plain
`feeds:`-only files are touched. Edits go through the GitHub contents API. Needs GH_REPO_CREATE_TOKEN. Prints ids and counts only.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from newsbot.niches import brain_repo_for, enabled_niches, load_registry, validate  # noqa: E402

MARKER = "# feeds-topup-v1"


def load_extras(root: Path = ROOT) -> dict:
    p = root / "brain-template" / "niche-extra-feeds.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {} if p.is_file() else {}


def append_feeds(text: str, extras: list[dict]) -> tuple[str, int]:
    """(new_text, number_added). Unchanged when already topped up, not a plain feeds file, or nothing is missing."""
    if MARKER in text:
        return text, 0
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return text, 0
    if not isinstance(data, dict) or set(data) != {"feeds"} or not isinstance(data["feeds"], list):
        return text, 0
    have = {str(f.get("url", "")).strip() for f in data["feeds"] if isinstance(f, dict)}
    add = [f for f in extras if f["url"] not in have]
    if not add:
        return text, 0
    body = text if text.endswith("\n") else text + "\n"
    for f in add:
        body += f"- name: {f['name']}\n  url: {f['url']}\n  tier: 2\n  lang: en\n  kind: rss\n"
    yaml.safe_load(body)                                      # the edited file must still parse
    return body + MARKER + "\n", len(add)


def _api(token: str, method: str, url: str, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "byteloom-topup",
        "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, {}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return 0, {}


def topup_brain(repo: str, extras: list[dict], token: str, api=_api) -> str:
    url = f"https://api.github.com/repos/{repo}/contents/config/sources.en.yaml"
    code, data = api(token, "GET", url)
    if code != 200 or "content" not in data:
        return "skipped"
    text = base64.b64decode(data["content"]).decode("utf-8")
    new, added = append_feeds(text, extras)
    if not added:
        return "ok"
    code, _ = api(token, "PUT", url, {"message": f"add {added} extra trusted feeds (more stories covered by two organisations)",
                                      "content": base64.b64encode(new.encode("utf-8")).decode(), "sha": data["sha"], "branch": "main"})
    return f"added={added}" if code in (200, 201) else "failed"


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
        print("GH_REPO_CREATE_TOKEN is not set: cannot top up niche feeds")
        return 0
    extras = load_extras()
    for n in enabled_niches(registry):
        if n["id"] in extras:
            print(f"niche {n['id']}: {topup_brain(brain_repo_for(n, registry), extras[n['id']], token)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
