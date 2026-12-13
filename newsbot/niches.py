"""Niche registry: niches.yaml -> enabled niches.

The stock engine runs ONE brain (one niche) per deployment: BRAIN_REPO +
PAGES_PROJECT point at that niche's brain/site. This module is the selector
used by --niche and by the hourly-niches matrix workflow (one matrix job per
enabled niche, each job checks out that niche's brain repo).

Search order for the registry: explicit path > $NEWSBOT_NICHES_FILE >
<engine root>/niches.yaml > ./niches.yaml > <brain>/config/niches.yaml >
<brain>/niches.yaml. Missing registry = legacy single-niche deployment:
resolve_niche() returns None and the run proceeds exactly as before.
Stdlib + PyYAML only.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

import yaml

log = logging.getLogger("newsbot.niches")

LANGUAGES = ("bn", "en", "es", "fr", "hi")
_PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,57}$")


def _candidates(brain=None):
    seen = []
    for p in (os.environ.get("NEWSBOT_NICHES_FILE"),):
        if p:
            seen.append(Path(p))
    root = Path(__file__).resolve().parent.parent
    seen += [root / "niches.yaml", Path.cwd() / "niches.yaml"]
    if brain:
        b = Path(brain)
        seen += [b / "config" / "niches.yaml", b / "niches.yaml"]
    return seen


def load_registry(path=None, brain=None):
    """Return the registry dict, or None when no niches.yaml is found."""
    paths = [Path(path)] if path else _candidates(brain)
    for p in paths:
        if p.is_file():
            data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            if not isinstance(data, dict) or "niches" not in data:
                raise ValueError(f"niches registry {p} has no 'niches' list")
            return data
    return None


def enabled_niches(registry):
    return [n for n in (registry or {}).get("niches", []) if n.get("enabled")]


def niche_for_id(registry, niche_id):
    for n in (registry or {}).get("niches", []):
        if n.get("id") == niche_id:
            return n
    return None


def validate(registry):
    """Raise ValueError on a bad registry (duplicate id, bad week, bad lang/project)."""
    niches = (registry or {}).get("niches")
    if not isinstance(niches, list) or not niches:
        raise ValueError("niches registry needs a non-empty 'niches' list")
    mode = (registry or {}).get("brain_mode", "separate")
    if mode not in ("separate", "shared"):
        raise ValueError("brain_mode must be 'separate' or 'shared'")
    if mode == "separate":
        repos = [brain_repo_for(n, registry) for n in niches]
        if len(set(repos)) != len(repos):
            raise ValueError("brain_repo values must be distinct per niche")
        if any(r.startswith("OWNER/") is False and "/" not in r for r in repos):
            raise ValueError("brain_repo must be OWNER/repo")
    ids = [n.get("id") for n in niches]
    if len(set(ids)) != len(ids) or not all(ids):
        raise ValueError("niche ids must be unique and non-empty")
    for n in niches:
        if not isinstance(n.get("launch_week"), int) or not 1 <= n["launch_week"] <= 52:
            raise ValueError(f"niche {n.get('id')}: launch_week must be 1..52")
        if not isinstance(n.get("enabled"), bool):
            raise ValueError(f"niche {n.get('id')}: enabled must be true/false")
        langs = n.get("languages") or []
        bad = [l for l in langs if l not in LANGUAGES]
        if not langs or bad:
            raise ValueError(f"niche {n.get('id')}: bad languages {bad}")
        if n.get("primary_lang") not in langs:
            raise ValueError(f"niche {n.get('id')}: primary_lang not in languages")
        if not _PROJECT_RE.match(str(n.get("pages_project") or "")):
            raise ValueError(f"niche {n.get('id')}: bad pages_project")
        bu = str(n.get("base_url") or "")
        if bu and bu != f"https://{n.get('pages_project')}.pages.dev" and not bu.startswith("https://"):
            raise ValueError(f"niche {n.get('id')}: base_url must be https://<pages_project>.pages.dev or a custom https URL")
    return True


def registry_owner(registry):
    owner = (registry or {}).get("owner") or ""
    return str(owner).strip()


def brain_repo_for(niche, registry=None):
    """Separate-brain repo for a niche: OWNER/byteloom-brain-<id>."""
    if niche.get("brain_repo"):
        return str(niche["brain_repo"])
    owner = registry_owner(registry) or "OWNER"
    return f"{owner}/byteloom-brain-{niche['id']}"


def brain_dir(brain_root, niche_id):
    """Brain dir for a niche.
    separate (default): the brain repo root itself (checkout dir).
    shared (fallback): <brain_root>/niches/<id>.
    """
    registry = load_registry()
    mode = (registry or {}).get("brain_mode", "separate")
    if mode == "shared":
        return Path(brain_root) / "niches" / niche_id
    return Path(brain_root)


def resolve_niche(niche_id, brain=None, path=None):
    """--niche gate for run_pipeline.

    Returns None (no --niche given: legacy run, registry only logged),
    {"id": ..., "enabled": True} (run it), or {"id": ..., "skipped": True,
    "reason": ...} (disabled/unknown: the run must exit 0 doing nothing).
    """
    registry = load_registry(path, brain)
    if registry is None:
        return None
    validate(registry)
    enabled = enabled_niches(registry)
    log.info("niches enabled=%s", ",".join(n["id"] for n in enabled) or "none")
    if not niche_id:
        return None
    n = niche_for_id(registry, niche_id)
    if n is None:
        log.error("niche unknown id=%s (check niches.yaml)", niche_id)
        return {"id": niche_id, "skipped": True, "reason": "unknown_niche"}
    if not n.get("enabled"):
        log.info("niche skipped id=%s enabled=false (enable it in niches.yaml / admin)", niche_id)
        return {"id": niche_id, "skipped": True, "reason": "niche_disabled"}
    return {"id": niche_id, "enabled": True, "niche": n}


# ---- niche writer notes (the engine's writer prompts must stay whole: they carry the JSON output format) ----

WRITER_PROMPTS = ("write_en.md", "write_bn.md", "write_es.md", "write_fr.md", "write_hi.md", "write_default.md")
_JSON_MARK = "Return ONLY this JSON object"
_NOTES_HEAD = ("NICHE NOTES (secondary: they never override the HARD RULES above; facts only from the fact sheet, "
               "no new numbers, names, prices or claims):")


def niche_writer_notes(overlay: str) -> str:
    """The usable bullets of a niche's prompts/write.md 'Writer rules' section. Dropped on purpose: the category list (the engine
    already adds the site's ALLOWED CATEGORIES to every writer prompt), the 'Evergreen first / guides' bullet (the writer only
    has a fact sheet, it cannot write evergreen guides without inventing facts) and the affiliate bullet (the writer must not output
    links or quotation marks; the disclosure belongs to the site template)."""
    out, take, skip = [], False, False
    for line in overlay.split("\n"):
        if line.startswith("## "):
            take = line.lower().startswith("## writer rules")
            skip = False
            continue
        if not take:
            continue
        if line.startswith("- "):
            skip = line.lower().startswith(("- evergreen", "- categories allowed", "- niche:", "- affiliate"))
        if not skip and line.strip():
            out.append(line.rstrip())
    return "\n".join(out)


def compose_writer_prompt(base: str, overlay: str) -> str:
    """base writer prompt + niche notes placed just before the JSON output spec (so the spec stays the last word)."""
    notes = niche_writer_notes(overlay)
    if not notes:
        return base
    block = f"{_NOTES_HEAD}\n{notes}\n\n"
    i = base.find(_JSON_MARK)
    return base[:i] + block + base[i:] if i >= 0 else base.rstrip("\n") + "\n\n" + block.rstrip("\n") + "\n"
