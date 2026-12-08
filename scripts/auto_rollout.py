#!/usr/bin/env python3
"""Automatic niche rollout: switch niches on, one launch step at a time, within the LLM capacity.

Reads rollout.yaml (next to niches.yaml):
  {auto: true, start_date: 2026-12-08, days_per_step: 7, niches_per_account: 1, max_niches: 0}
Step number today = (today - start_date) // days_per_step + 1. A niche is DUE when its launch_week <= step, it is not
enabled yet, it was never handled before (rollout-state.json), and it does not say auto_rollout: false.
Capacity guard: at most max_niches niches are enabled at once (0 = number of Cloudflare LLM accounts * niches_per_account),
because the free Workers AI allowance (10,000 neurons per account and day) is shared by ALL sites; spreading it over more
niches than it can feed makes every niche publish nothing. Adding accounts raises the limit by itself.
Only ever switches niches ON; a niche you switch off later stays off (it is remembered as handled).
Prints counts and ids only. Needs PyYAML. CFLLM_ACCOUNTS (optional env) is only counted, never printed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def count_accounts(raw: str | None) -> int:
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return 1
    n = len([k for k, v in (data.items() if isinstance(data, dict) else []) if isinstance(v, dict) and v.get("a") and v.get("t")])
    return max(1, n)                                   # no pool secret: the engine falls back to the one deploy account


def _as_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None


def current_step(start: date, today: date, days_per_step: int) -> int:
    if today < start:
        return 0
    return (today - start).days // max(1, days_per_step) + 1


def set_enabled_in_text(text: str, niche_id: str) -> str:
    """Flip the `enabled:` line of one niche block to true (same shape the dashboard toggle edits)."""
    lines, inside, changed = text.split("\n"), False, False
    for i, line in enumerate(lines):
        m = re.match(r"^- id:\s*(\S+)\s*$", line)
        if m:
            inside = m.group(1) == niche_id
        elif line.startswith("- id:"):
            inside = False
        if inside:
            e = re.match(r"^(\s*enabled:\s*)(true|false)\s*$", line)
            if e:
                lines[i], changed = e.group(1) + "true", True
                break
    if not changed:
        raise ValueError(f"niche {niche_id}: no enabled flag found")
    return "\n".join(lines)


def plan(registry: dict, handled: set[str], today: date, accounts: int) -> tuple[list[str], dict]:
    """-> (niche ids to switch on now, info). Pure function: no file access."""
    cfg = registry.get("rollout") or {}
    info = {"auto": bool(cfg.get("auto", False)), "step": 0, "limit": 0, "enabled": 0}
    niches = registry.get("niches") or []
    enabled_now = [n["id"] for n in niches if n.get("enabled")]
    info["enabled"] = len(enabled_now)
    if not info["auto"]:
        return [], info
    start = _as_date(cfg.get("start_date"))
    if start is None:
        return [], info
    step = current_step(start, today, int(cfg.get("days_per_step", 7) or 7))
    explicit = int(cfg.get("max_niches", 0) or 0)
    limit = explicit if explicit > 0 else accounts * max(1, int(cfg.get("niches_per_account", 1) or 1))
    info.update(step=step, limit=limit)
    room = limit - len(enabled_now)
    due = []
    for n in sorted(niches, key=lambda x: (x.get("launch_week", 99), x["id"])):
        if room <= 0:
            break
        if n.get("enabled") or n["id"] in handled or n.get("auto_rollout") is False:
            continue
        if int(n.get("launch_week", 99)) <= step:
            due.append(n["id"])
            room -= 1
    return due, info


def run(niches_path: Path, state_path: Path, today: date, accounts: int, write: bool = True,
        rollout_path: Path | None = None) -> list[str]:
    text = niches_path.read_text(encoding="utf-8")
    registry = yaml.safe_load(text) or {}
    rp = rollout_path or niches_path.with_name("rollout.yaml")
    try:
        registry["rollout"] = yaml.safe_load(rp.read_text(encoding="utf-8")) or {}
    except OSError:
        registry["rollout"] = {}                            # no rollout.yaml: rollout stays off
    try:
        handled = set(json.loads(state_path.read_text(encoding="utf-8")).get("handled", []))
    except (OSError, ValueError):
        handled = set()
    handled |= {n["id"] for n in registry.get("niches", []) if n.get("enabled")}   # already on (or switched on by hand)
    due, info = plan(registry, handled, today, accounts)
    for nid in due:
        text = set_enabled_in_text(text, nid)
        handled.add(nid)
    yaml.safe_load(text)                                    # the edited file must still parse
    if write:
        if due:
            niches_path.write_text(text, encoding="utf-8")
        state_path.write_text(json.dumps({"handled": sorted(handled)}, indent=1) + "\n", encoding="utf-8")
    print(f"rollout auto={info['auto']} step={info['step']} limit={info['limit']} enabled_before={info['enabled']} "
          f"switched_on={','.join(due) or 'none'}")
    return due


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--niches", default=str(ROOT / "niches.yaml"))
    ap.add_argument("--state", default=str(ROOT / "rollout-state.json"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    run(Path(a.niches), Path(a.state), date.today(), count_accounts(os.environ.get("CFLLM_ACCOUNTS")), write=not a.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
