#!/usr/bin/env python3
"""Weekly human spot-check report for a NewsBot brain (report only, never publishes).

Reads a brain checkout (--brain, default "brain") and prints a Markdown report:
  * up to 5 randomly sampled recently published articles (newest first by
    mtime, sampled with --seed so the same seed gives the same 5), each with
    language, slug, word count, AI-disclosure flag, source-citation count
    ([S#] markers) and whether its title duplicates another published title;
  * rejected/ counts for the last 7 days and the top rejection reasons
    (read best-effort from each file's `rejected:` front-matter).

Stdlib only. No network, no LLM calls, no secrets. Never crashes on an
unreadable file — it is skipped and counted. Exit 0 always, unless the
brain directory is missing (exit 2). With --write the same report is also
written to <brain>/state/quality-report.md (the weekly workflow commits
that file back with brain_commit.sh state).
"""
import argparse
import random
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

MARKER = re.compile(r"\[S\d+\]")


def norm_title(title: str) -> str:
    t = unicodedata.normalize("NFKC", title or "").lower()
    t = re.sub(r"[^a-z0-9\u0980-\u09ff ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def split_front_matter(text: str):
    """Return (front_matter_text, body_text); front matter is the first --- block."""
    if not text.startswith("---"):
        return "", text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return "", text
    return parts[1], parts[2]


def fm_date(fm: str):
    """Timestamp from front-matter date/lastmod (ISO), else None."""
    for key in ("lastmod", "date"):
        v = fm_field(fm, key)
        if v:
            try:
                d = datetime.fromisoformat(v.replace("Z", "+00:00"))
                return d.timestamp() if d.tzinfo else d.replace(tzinfo=timezone.utc).timestamp()
            except ValueError:
                continue
    return None


def fm_field(fm: str, key: str):
    m = re.search(rf"^{re.escape(key)}:\s*(.+?)\s*$", fm, re.M)
    return m.group(1).strip().strip("'\"") if m else ""


def fm_list(fm: str, key: str):
    """Best-effort list under `key:` in front matter (lines starting with '- ')."""
    m = re.search(rf"^\s*{re.escape(key)}:\s*$", fm, re.M)
    if not m:
        m2 = re.search(rf"^\s*{re.escape(key)}:\s*\[(.*?)\]", fm, re.M | re.S)
        return [x.strip().strip("'\"") for x in m2.group(1).split(",") if x.strip()] if m2 else []
    out = []
    for line in fm[m.end():].splitlines():
        s = line.strip()
        if s.startswith("- "):
            out.append(s[2:].strip().strip("'\""))
        elif s and not s.startswith("#"):
            break
    return out


def fm_rejected(fm: str):
    """Return (failures, review) lists from a `rejected:` front-matter block."""
    m = re.search(r"^rejected:\s*$", fm, re.M)
    if not m:
        return [], []
    block = fm[m.end():]
    # cut the block at the next top-level (non-indented) key
    cut = re.search(r"^[A-Za-z_][^:\n]*:", block, re.M)
    if cut:
        block = block[:cut.start()]
    return fm_list(block, "failures"), fm_list(block, "review")


def read_article(path: Path):
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    fm, body = split_front_matter(text)
    title = fm_field(fm, "title") or path.stem
    slug = fm_field(fm, "slug") or path.stem
    ai = fm_field(fm, "ai_assisted").lower() == "true"
    disclosure = ai or ("AI-assisted" in body) or ("এআই-সহায়তায়" in body)
    words = len(re.findall(r"\S+", body))
    markers = len(set(MARKER.findall(body)))
    return {
        "path": path, "title": title, "slug": slug, "lang": path.parent.name,
        "words": words, "markers": markers, "disclosure": disclosure,
        "mtime": fm_date(fm) or path.stat().st_mtime, "norm": norm_title(title),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Weekly spot-check report for a NewsBot brain.")
    ap.add_argument("--brain", default="brain", help="brain checkout dir")
    ap.add_argument("--seed", type=int, default=7, help="random seed for the sample (same seed, same 5)")
    ap.add_argument("--write", action="store_true", help="also write <brain>/state/quality-report.md")
    ap.add_argument("--sample", type=int, default=5, help="how many articles to sample")
    args = ap.parse_args(argv)
    brain = Path(args.brain)
    if not brain.is_dir():
        print(f"brain dir not found: {brain}", file=sys.stderr)
        return 2

    now = datetime.now(timezone.utc)
    week_ago = now - timedelta(days=7)

    # ---- published articles ----
    articles, skipped = [], 0
    content = brain / "content"
    if content.is_dir():
        for path in sorted(content.rglob("*.md")):
            if "pages" in path.parts:
                continue  # static pages (editorial, corrections) are not articles
            a = read_article(path)
            if a is None:
                skipped += 1
            else:
                articles.append(a)
    title_counts = {}
    for a in articles:
        key = (a["lang"], a["norm"])
        title_counts[key] = title_counts.get(key, 0) + 1
    for a in articles:
        a["dup"] = title_counts[(a["lang"], a["norm"])] > 1
    newest = sorted(articles, key=lambda a: a["mtime"], reverse=True)[:50]
    rng = random.Random(args.seed)
    sample = rng.sample(newest, min(args.sample, len(newest))) if newest else []

    # ---- rejected in the last 7 days ----
    rej_total, rej_week, reasons = 0, 0, {}
    rejected = brain / "rejected"
    if rejected.is_dir():
        for path in sorted(rejected.rglob("*.md")):
            rej_total += 1
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            fm_r, _ = split_front_matter(text)
            ts = fm_date(fm_r)
            mtime = (datetime.fromtimestamp(ts, tz=timezone.utc) if ts else
                     datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc))
            if mtime < week_ago:
                continue
            rej_week += 1
            fm, _ = split_front_matter(text)
            failures, review = fm_rejected(fm)
            for r in failures + review:
                reasons[r] = reasons.get(r, 0) + 1

    lines = []
    lines.append(f"# Weekly quality report — {now.date().isoformat()}")
    lines.append("")
    lines.append(f"Brain: `{brain}` — published articles: {len(articles)}"
                + (f" ({skipped} unreadable skipped)" if skipped else "")
                + f" — rejected total: {rej_total}, last 7 days: {rej_week}")
    lines.append("")
    lines.append(f"## Sampled articles ({len(sample)} — read these this week)")
    lines.append("")
    if not sample:
        lines.append("No published articles yet — nothing to sample.")
    else:
        lines.append("| lang | slug | words | sources [S#] | AI disclosure | duplicate title |")
        lines.append("|---|---|---|---|---|---|")
        for a in sample:
            lines.append(f"| {a['lang']} | {a['slug']} | {a['words']} | {a['markers']} | "
                         f"{'yes' if a['disclosure'] else 'NO — check'} | "
                         f"{'YES — same title twice' if a['dup'] else 'no'} |")
        lines.append("")
        lines.append("What to check by hand: does each sampled article read true, are its "
                     "numbers/names in the sources, and does the title match the body?")
    lines.append("")
    lines.append("## Rejected, last 7 days")
    lines.append("")
    if not reasons:
        lines.append(f"{rej_week} rejected in the last 7 days, no reasons readable from front-matter.")
    else:
        lines.append("| reason | count |")
        lines.append("|---|---|")
        for reason, n in sorted(reasons.items(), key=lambda kv: -kv[1]):
            lines.append(f"| {reason} | {n} |")
        lines.append("")
        lines.append("A reason spiking (e.g. `unsupported_number`) means the writer keeps "
                     "inventing that kind of fact — look at one rejected file before changing anything.")
    lines.append("")
    report = "\n".join(lines)
    print(report)
    if args.write:
        out = brain / "state" / "quality-report.md"
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(report + "\n", encoding="utf-8")
            print(f"\nwrote {out}", file=sys.stderr)
        except OSError as e:
            print(f"could not write report: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
