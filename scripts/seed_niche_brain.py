#!/usr/bin/env python3
"""Seed ONE niche into a SHARED brain repo (the enable-only path).

Why shared brain: the existing BRAIN_REPO_TOKEN is a fine-grained token
limited to ONE brain repo with Contents read/write only (docs/FIRST_RUN.md:13)
and no code anywhere in the original repo creates GitHub repos
(no POST /user/repos in newsbot/, scripts/ or dashboard/). So a new
per-niche brain repo CANNOT be auto-created with the existing tokens.
The shared brain (the existing newsbot-brain) already exists and the
token can already push to it — so each niche lives as a complete
mini-brain under niches/<id>/ inside that one repo:

  <shared-brain>/niches/<id>/
    config/newsbot.yaml  config/llm.yaml  config/sources.<lang>.yaml
    prompts/extract.md prompts/verify.md prompts/update.md prompts/qa_check.md
    prompts/write_en.md prompts/write_bn.md prompts/write_default.md
    content/<lang>/.gitkeep  state/.gitkeep  rejected/.gitkeep

The engine already supports this: load_config(brain) reads
<brain>/config/newsbot.yaml + <brain>/config/sources.*.yaml, prompts.py
falls back to the engine template when a brain prompt is missing, and
brain_commit.sh / deploy-needed / mark-deployed / build_sites.py all take
--brain <dir>, so --brain brain/niches/<id> works unchanged.

Usage:
  python scripts/seed_niche_brain.py --niche tech-gadgets --brain brain [--dry-run]
  --template defaults to brain-template/ next to the engine root.

Rules: idempotent, never overwrites an existing niches/<id>/config/newsbot.yaml
(prints SKIP for it); only fills missing files. Never prints secrets.
Exit 0 = seeded (or already seeded / dry-run plan), 2 = bad args/registry.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from newsbot.niches import WRITER_PROMPTS, compose_writer_prompt, load_registry, niche_for_id, validate, brain_repo_for  # noqa: E402

TEMPLATE_PROMPTS = ("extract.md", "verify.md", "update.md", "qa_check.md", "translate.md") + WRITER_PROMPTS


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _write(p: Path, text: str, dry: bool) -> str:
    if p.exists():
        return "exists"
    if not dry:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return "created"


def _read_first(*paths):
    """First existing file's text; raises FileNotFoundError naming all tried paths."""
    for q in paths:
        if q.is_file():
            return q.read_text(encoding="utf-8")
    raise FileNotFoundError(f"none of {[str(q) for q in paths]} exists (overlay must be applied on the real engine repo, where brain-template/config + prompts exist)")


def seed(niche: dict, brain_root: Path, template_root: Path, dry: bool, mode: str = "shared") -> list[str]:
    nid = niche["id"]
    dest = brain_root if mode == "separate" else brain_root / "niches" / nid
    src = template_root / "niches" / nid
    if not src.is_dir():
        raise FileNotFoundError(f"niche template not found: {src}")
    log: list[str] = []
    project = niche["pages_project"]
    base_url = f"https://{project}.pages.dev"

    # 1. config/newsbot.yaml — never overwrite an existing one.
    cfg_src = src / "config" / "newsbot.yaml"
    cfg_dst = dest / "config" / "newsbot.yaml"
    if cfg_dst.exists():
        log.append(f"SKIP config/newsbot.yaml (already exists, your edits are kept)")
    else:
        text = _read(cfg_src)
        # The template ships base_url https://example.pages.dev; a niche must
        # deploy to its own auto-created Pages URL, never the placeholder.
        text = text.replace("https://example.pages.dev", base_url)
        log.append(f"{_write(cfg_dst, text, dry)} config/newsbot.yaml base_url={base_url}")

    # 2. config/llm.yaml — from the engine brain-template (same for every niche).
    llm_src = template_root / "config" / "llm.yaml"
    llm_text = _read_first(llm_src, src / "config" / "llm.yaml")
    log.append(f"{_write(dest / 'config' / 'llm.yaml', llm_text, dry)} config/llm.yaml")

    # 3. sources: niche feeds first; bn+en must both exist because the
    # original setup_check.py requires them (BRAIN_FILES). If the niche
    # ships only one, fall back to the generic template feeds for the
    # missing language and say so — never invent a feed.
    for lang in ("en", "bn"):
        f = src / "config" / f"sources.{lang}.yaml"
        if f.is_file():
            log.append(f"{_write(dest / 'config' / f'sources.{lang}.yaml', _read(f), dry)} config/sources.{lang}.yaml (niche feeds)")
        else:
            fb = template_root / "config" / f"sources.{lang}.yaml"
            log.append(f"{_write(dest / 'config' / f'sources.{lang}.yaml', _read_first(fb, src / 'config' / f'sources.{lang}.yaml'), dry)} config/sources.{lang}.yaml (template fallback, VERIFY feeds)")

    # 4. prompts: the full proven template set. The niche's writer rules (prompts/write.md) are ADDED to every writer prompt as
    # secondary notes; they used to REPLACE write_en.md / write_bn.md, which deleted the JSON output format and made every
    # English and Bengali draft fail with SchemaError.
    write_md = src / "prompts" / "write.md"
    overlay = _read(write_md) if write_md.is_file() else ""
    for name in TEMPLATE_PROMPTS:
        base = _read_first(template_root / "prompts" / name, src / "prompts" / name)
        if name in WRITER_PROMPTS and overlay:
            base = compose_writer_prompt(base, overlay)
        log.append(f"{_write(dest / 'prompts' / name, base, dry)} prompts/{name}")

    # 5. dirs the engine expects (setup_check BRAIN_DIRS + state + rejected).
    for lang in niche["languages"]:
        log.append(f"{_write(dest / 'content' / lang / '.gitkeep', '', dry)} content/{lang}/.gitkeep")
    log.append(f"{_write(dest / 'state' / '.gitkeep', '', dry)} state/.gitkeep")
    log.append(f"{_write(dest / 'rejected' / '.gitkeep', '', dry)} rejected/.gitkeep")

    # 6. niche reference docs (never read by the engine, kept for the owner).
    for name in ("README.md", "affiliate.md", "evergreen-topics.md", "site-names.md", "launch-checklist.md"):
        f = src / name
        if f.is_file():
            log.append(f"{_write(dest / name, _read(f), dry)} {name} (reference)")
    return log


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--niche", required=True)
    ap.add_argument("--brain", default="brain", help="brain checkout dir: shared root (shared mode) or new repo root (separate mode)")
    ap.add_argument("--mode", default="shared", choices=["shared", "separate"], help="shared = dest niches/<id>/ ; separate = dest is the repo root itself")
    ap.add_argument("--target-repo", default=None, help="separate mode: OWNER/byteloom-brain-<id> (for logging only; creation is done by setup_niche.py)")
    ap.add_argument("--template", default=None, help="engine brain-template dir")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    try:
        registry = load_registry()
        validate(registry)
    except (ValueError, FileNotFoundError) as e:
        print(f"FAIL niches registry: {e}")
        return 2
    niche = niche_for_id(registry, a.niche)
    if niche is None:
        print(f"FAIL unknown niche id={a.niche}")
        return 2
    root = Path(__file__).resolve().parent.parent
    template = Path(a.template) if a.template else root / "brain-template"
    brain = Path(a.brain)
    print(f"niche={a.niche} brain_mode={a.mode} target_repo={a.target_repo or brain_repo_for(niche, registry) if a.mode=='separate' else 'shared-brain'} pages_project={niche['pages_project']}")
    print(f"base_url=https://{niche['pages_project']}.pages.dev (auto, custom domain is optional later)")
    try:
        for line in seed(niche, brain, template, a.dry_run, mode=a.mode):
            print(f"seed {line}")
    except FileNotFoundError as e:
        print(f"FAIL {e}")
        return 2
    print("seed done (dry-run: nothing was written)" if a.dry_run else "seed done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
