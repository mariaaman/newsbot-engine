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
MARKER2 = "# tuned-v2"
MARKER2_LINE = (f"{MARKER2}: publishing settings aligned with the main site (6 facts to write, 250 words, no model rewrites, "
                "review-level drafts publish, 6000 tokens, lead language en + translations). Edit freely: never re-applied.")
MARKER_LINE = (f"{MARKER}: scoring aligned with the main site (2 independent sources, score threshold 0.45, breadth_norm 4, "
               "3h velocity window). Edit freely: it is never re-applied.")


def _tune_v1(text: str) -> tuple[str, list[str]]:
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



MARKER3 = "# tuned-v3"
MARKER3_LINE = (f"{MARKER3}: daily publishing fallback (limits.single_source_fallback_hours): when nothing was published for that long, "
                "one trusted source is enough for ONE attributed story. Set the hours to 0 to switch it off. Edit freely: never re-applied.")
# low-risk topics only: a wrong detail in a single-source gadget/game/car story is cheap; money, health, visa/job rules and
# sports/celebrity rumours always keep the normal two-organisation rule.
FALLBACK_NICHES = frozenset({"tech-gadgets", "ai-tools-remote-work", "gaming", "home-smart-diy", "food-recipes", "pets",
                             "auto-bike-ev"})
FALLBACK_HOURS = 20

_MIN_WORDS_OLD = {"bn": "450", "en": "500", "es": "500", "fr": "500", "hi": "500"}
_MIN_WORDS_NEW = {"bn": "220", "en": "250", "es": "250", "fr": "250", "hi": "250"}


def _tune_v2(text: str) -> tuple[str, list[str]]:
    """Second step: the settings that still blocked publishing after v1 (logs 2026-12-12/13: facts too thin, min_words, review
    drafts rejected, model rewrites that failed again, cut-off answers, every language written from scratch)."""
    if MARKER2 in text:
        return text, []
    out, changes, section, sub = [], [], None, None
    for line in text.split("\n"):
        m = re.match(r"^([A-Za-z_]+):\s*(#.*)?$", line)
        if m:
            section, sub = m.group(1), None
            out.append(line)
            if section == "write":
                if not re.search(r"^\s+max_tokens:", text, re.M):
                    out.append("  max_tokens: 6000")
                    changes.append("write.max_tokens ->6000")
                if not re.search(r"^\s+translate_from:", text, re.M):
                    out.append("  translate_from: en")
                    changes.append("write.translate_from ->en")
            continue
        s = re.match(r"^  ([A-Za-z_]+):\s*(#.*)?$", line)
        if s:
            sub = s.group(1)
        rules = (
            (r"^(  min_facts_to_write:\s*)12(\s*(?:#.*)?)$", "research", "min_facts_to_write 12->6", r"\g<1>6\g<2>"),
            (r"^(  max_repair_attempts:\s*)2(\s*(?:#.*)?)$", "qa", "max_repair_attempts 2->0", r"\g<1>0\g<2>"),
            (r"^(  on_review:\s*)reject(\s*(?:#.*)?)$", "publish", "on_review reject->publish", r"\g<1>publish\g<2>"),
        )
        done = False
        for rx, sec, label, repl in rules:
            if section == sec and re.match(rx, line):
                line = re.sub(rx, repl, line)
                changes.append(label)
                done = True
                break
        if not done and section == "qa" and sub == "min_words":
            w = re.match(r"^(    )(bn|en|es|fr|hi):\s*([0-9]+)(\s*(?:#.*)?)$", line)
            if w and w.group(3) == _MIN_WORDS_OLD[w.group(2)]:
                line = f"{w.group(1)}{w.group(2)}: {_MIN_WORDS_NEW[w.group(2)]}{w.group(4)}"
                changes.append(f"min_words.{w.group(2)} {w.group(3)}->{_MIN_WORDS_NEW[w.group(2)]}")
        out.append(line)
    if not changes:
        return text, []
    return MARKER2_LINE + "\n" + "\n".join(out), changes


def _tune_v3(text: str, niche_id: str | None) -> tuple[str, list[str]]:
    if MARKER3 in text or niche_id not in FALLBACK_NICHES:
        return text, []
    if re.search(r"^\s+single_source_fallback_hours:", text, re.M):
        return text, []                                       # already set by hand
    out, changes = [], []
    for line in text.split("\n"):
        out.append(line)
        if re.match(r"^limits:\s*(#.*)?$", line):
            out.append(f"  single_source_fallback_hours: {FALLBACK_HOURS}")
            out.append("  single_source_threshold: 0.3")
            changes.append(f"single_source_fallback_hours ->{FALLBACK_HOURS}")
    if not changes:
        return text, []
    return MARKER3_LINE + "\n" + "\n".join(out), changes


def tune_text(text: str, niche_id: str | None = None) -> tuple[str, list[str]]:
    """v1 (scoring), v2 (publishing), v3 (daily single-source fallback, low-risk niches only). Each step runs once per brain
    (marker line) and changes only old default values."""
    t1, c1 = _tune_v1(text)
    t2, c2 = _tune_v2(t1)
    t3, c3 = _tune_v3(t2, niche_id)
    return t3, c1 + c2 + c3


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


def tune_brain(repo: str, token: str, api=_api, niche_id: str | None = None) -> str:
    url = f"https://api.github.com/repos/{repo}/contents/config/newsbot.yaml"
    code, data = api(token, "GET", url)
    if code != 200 or "content" not in data:
        return "skipped"                                   # no brain yet / API trouble: touch nothing
    text = base64.b64decode(data["content"]).decode("utf-8")
    new, changes = tune_text(text, niche_id)
    if not changes:
        return "ok"
    code, _ = api(token, "PUT", url, {"message": "tune: align scoring and publishing settings with the main site",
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
        print(f"niche {n['id']}: {tune_brain(brain_repo_for(n, registry), token, niche_id=n['id'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
