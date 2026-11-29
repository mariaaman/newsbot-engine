#!/usr/bin/env python3
"""Evergreen freshness check for a NewsBot brain (report only, never edits).

Lists published articles older than 30 days and flags the ones that mention
prices, so a human can verify them before trusting them — prices and offers
go stale, and the engine must never auto-insert or auto-update a price.

Usage:
  python scripts/evergreen_check.py --brain brain --niche tech-gadgets
  python scripts/evergreen_check.py --brain brain --all        # shared-brain layout: niches/<id>/ under the brain root

For separate-brain niches, --brain must point at THAT niche's brain checkout
(e.g. the byteloom-brain-<id> repo), because each niche has its own repo and
its content lives at the repo root, not under niches/<id>/. --all only makes
sense for a shared brain where content lives under niches/<id>/content/.

Stdlib only. No network, no LLM calls, no secrets. Missing dirs print
"no content yet" and exit 0. Exit 0 always (a stale price is a warning
for a human, not a failure).
"""
import argparse
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Price-like patterns: currency symbols, currency words, the words for price.
PRICE_RE = re.compile(
    r"[৳$€£₹]|BDT|USD|TK\b|taka|price|prices|দাম|মূল্য|টাকা",
    re.IGNORECASE,
)
OLD_DAYS = 30


def file_date(path: Path, text: str):
    """Front-matter date/lastmod if present, else mtime (checkout time lies)."""
    if text.startswith("---"):
        parts = text.split("---", 2)
        fm = parts[1] if len(parts) >= 3 else ""
        for key in ("lastmod", "date"):
            m = re.search(rf"^{key}:\s*['\"]?([^'\"\n]+)['\"]?\s*$", fm, re.M)
            if m:
                try:
                    d = datetime.fromisoformat(m.group(1).strip().replace("Z", "+00:00"))
                    return (d.timestamp() if d.tzinfo else
                            d.replace(tzinfo=timezone.utc).timestamp())
                except ValueError:
                    continue
    return path.stat().st_mtime


def check_dir(content_dir: Path, label: str, cutoff: float, out: list):
    if not content_dir.is_dir():
        out.append(f"{label}: no content yet")
        return 0, 0
    old_total = flagged = 0
    for path in sorted(content_dir.rglob("*.md")):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            mtime = file_date(path, text)
        except OSError:
            continue
        if mtime >= cutoff:
            continue
        old_total += 1
        age = (datetime.now(timezone.utc) - datetime.fromtimestamp(mtime, tz=timezone.utc)).days
        if PRICE_RE.search(text):
            flagged += 1
            out.append(f"STALE-PRICE? {label} {path.parent.name}/{path.stem} "
                       f"({age}d old) — mentions a price, verify before trusting")
    return old_total, flagged


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Flag old articles that mention prices.")
    ap.add_argument("--brain", default="brain", help="brain checkout dir")
    ap.add_argument("--niche", default="", help="niche id (label only; content is read from --brain)")
    ap.add_argument("--all", action="store_true",
                    help="shared-brain layout: check niches/<id>/content/ for every niche")
    ap.add_argument("--days", type=int, default=OLD_DAYS, help="older than this many days counts as old")
    args = ap.parse_args(argv)
    brain = Path(args.brain)
    if not brain.is_dir():
        print(f"brain dir not found: {brain}", file=sys.stderr)
        return 2
    cutoff = (datetime.now(timezone.utc) - timedelta(days=args.days)).timestamp()
    out = [f"# Evergreen freshness — {datetime.now(timezone.utc).date().isoformat()} "
           f"(older than {args.days} days)"]
    total_old = total_flagged = 0
    if args.all:
        niches = brain / "niches"
        if not niches.is_dir():
            print("\n".join(out + ["no niches/ dir — this is not a shared brain; "
                                   "use --brain <niche-brain-checkout> instead"]))
            return 0
        for niche_dir in sorted(niches.iterdir()):
            if not niche_dir.is_dir():
                continue
            o, f = check_dir(niche_dir / "content", niche_dir.name, cutoff, out)
            total_old += o
            total_flagged += f
    else:
        label = args.niche or brain.name
        o, f = check_dir(brain / "content", label, cutoff, out)
        total_old += o
        total_flagged += f
    out.append("")
    out.append(f"Old articles (> {args.days}d): {total_old} — of those, mentioning a price: {total_flagged}.")
    out.append("A flagged article is NOT wrong by itself — it only means a human "
               "should check the price/offer before the article is trusted or updated.")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
