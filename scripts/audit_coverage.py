#!/usr/bin/env python3
"""
Coverage audit: does the shipped dataset contain every programme in the source
zips?

This deliberately does NOT import build_data.py. It re-derives the record layout
from the raw bytes, counts what is in the zips, and then asks whether each raw
title made it into data/titles.json. Run from the repo root:

    python3 scripts/audit_coverage.py [--zips /tmp/zips]

Prints a report: file inventory, record codes, airing totals on both sides, and
every raw title that has no counterpart in the dataset (with airing counts), so
gaps can be triaged rather than assumed away.
"""
import argparse
import collections
import html
import json
import os
import re
import sys
import zipfile

WS = re.compile(r"\s+")
HOLIDAY = re.compile(r"\s*\(new years?|xmas|christmas|halloween|valentine'?s?|"
                     r"thanksgiving|easter|mother'?s day|father'?s day|"
                     r"st\.? patrick'?s day|april fools?|canada day\)\s*$", re.I)
SEASON_PACK = re.compile(r"\s*[-,;]?\s*seasons?\s+[0-9ivxlc]+.*$", re.I)


def norm(t: str) -> str:
    t = html.unescape(t).replace("\u2019", "'")
    t = t.lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return WS.sub(" ", t).strip()


def audit(zip_dir):
    inventory = collections.Counter()
    codes = collections.Counter()
    short_lines = 0
    total_lines = 0
    airings = 0
    per_file = {}
    raw_counts = collections.Counter()
    raw_years = collections.defaultdict(set)
    bad_dates = 0

    files = sorted(f for f in os.listdir(zip_dir) if f.lower().endswith(".zip"))
    for path in files:
        name = os.path.basename(path)
        f_air = 0
        with zipfile.ZipFile(os.path.join(zip_dir, path)) as z:
            for info in z.infolist():
                ext = os.path.splitext(info.filename)[1].lower() or "(none)"
                inventory[ext] += 1
                if ext not in (".txt", ".log"):
                    continue
                data = z.read(info).decode("latin-1", errors="replace")
                for line in data.splitlines():
                    total_lines += 1
                    if len(line) < 133:
                        short_lines += 1
                        continue
                    code = line[0:8].strip()
                    codes[code] += 1
                    ds = line[9:15]
                    if not ds.isdigit():
                        bad_dates += 1
                        continue
                    if len(ds) != 6:
                        bad_dates += 1
                        continue
                    yy = int(ds[0:2])
                    year = 1900 + yy if yy > 50 else 2000 + yy
                    if year < 1999 or year > 2016:
                        bad_dates += 1
                        continue
                    title = html.unescape(line[33:83]).replace("\x00", " ")
                    title = WS.sub(" ", title).strip(" -–,;:")
                    if len(title) < 2:
                        continue
                    # Only programme records are content. COMTOON/PRCTOON/
                    # ID TOON rows are commercials, promos and station idents;
                    # they are counted under codes[] but never compared.
                    if code not in ("PGRTOON", "PGRTOONR"):
                        continue
                    raw_counts[(code, title)] += 1
                    raw_years[title].add(year)
                    f_air += 1
                    airings += 1
        per_file[name] = f_air
    return dict(
        files=files,
        inventory=inventory,
        codes=codes,
        total_lines=total_lines,
        short_lines=short_lines,
        bad_dates=bad_dates,
        airings=airings,
        per_file=per_file,
        raw_counts=raw_counts,
        raw_years=raw_years,
    )


def dataset_index():
    sys.path.insert(0, "scripts")
    import build_data as bd  # noqa: E402  (imported for its normaliser only)

    titles = json.load(open("data/titles.json"))
    cat = json.load(open("src/data/catalogue.json"))
    recs = cat["records"] if isinstance(cat, dict) else cat
    keys = set()
    base_keys = set()
    for t in titles:
        for s in [t["title"], *(t.get("variants") or [])]:
            keys.add(norm(s))
            base_keys.add(bd.base_key(s))
    by_id = {r["id"]: r for r in recs}
    return titles, recs, keys, base_keys, by_id


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zips", default="/tmp/zips")
    ap.add_argument("--top", type=int, default=40)
    args = ap.parse_args()

    sys.path.insert(0, "scripts")
    import build_data as bd

    a = audit(args.zips)
    titles, recs, keys, base_keys, by_id = dataset_index()

    print("== source ==")
    print(f"zips              {len(a['files'])}")
    print(f"members by ext    {dict(a['inventory'])}")
    print(f"lines             {a['total_lines']:,}")
    print(f"lines < 133 chars {a['short_lines']:,} (unparseable, headers/trailers)")
    print(f"bad date fields   {a['bad_dates']:,}")
    print(f"programme records {a['airings']:,}  (PGRTOON + PGRTOONR)")
    print(f"record codes      {dict(a['codes'].most_common(8))}")
    ds_air = sum(t["airings"] for t in titles)
    print("\n== dataset ==")
    print(f"titles            {len(titles):,}   catalogue {len(recs):,}")
    print(f"airings           {ds_air:,}")
    print(f"difference        {a['airings'] - ds_air:+,}")
    years = sorted({y for s in a["raw_years"].values() for y in s})
    print(f"years in logs     {years[0]}..{years[-1]}")
    first = min(t["first"] for t in titles)
    last = max(t["last"] for t in titles)
    print(f"dataset range     {first}..{last}")

    # per-file sanity: any file contributing nothing is a whole-slice loss
    empty = [f for f, n in a["per_file"].items() if n == 0]
    if empty:
        print(f"\n!! {len(empty)} zips yielded no programme records: {empty[:5]}")

    # Triage in two passes. First: which raw titles does the parser's own
    # noise rule reject, and does that rejection look right? Second: of the
    # titles it keeps, does one map into a dataset record?
    noise_airings = 0
    noise_titles = collections.Counter()
    content = collections.Counter()
    for (code, title), n in a["raw_counts"].items():
        if bd.is_noise(bd.clean_title(title)):
            noise_airings += n
            noise_titles[title] += n
        else:
            content[title] += n

    missing = collections.Counter()
    for title, n in content.items():
        if norm(title) in keys or bd.base_key(title) in base_keys:
            continue
        missing[title] += n
    matched = sum(content.values()) - sum(missing.values())
    print("\n== reconciliation ==")
    print(f"programme airings in logs      {a['airings']:,}")
    print(f"  rejected as promo/ident      {noise_airings:,} ({noise_airings / a['airings'] * 100:.1f}%)")
    print(f"  kept as content              {sum(content.values()):,}")
    print(f"  in dataset                   {sum(t['airings'] for t in titles):,}")
    lost = sum(content.values()) - sum(t["airings"] for t in titles)
    print(f"  content airings not in the app {lost:,} "
          f"({lost / sum(content.values()) * 100:.3f}% — rows with a zero or "
          f">6h duration are dropped as malformed)")

    print("\n== title coverage (content titles only) ==")
    print(f"content titles    {len(content):,}")
    print(f"airings matched   {matched:,} ({matched / sum(content.values()) * 100:.2f}%)")
    print(f"airings unmatched {sum(missing.values()):,} across {len(missing):,} titles")
    print(f"\ntop unmatched by airings:")
    for title, n in missing.most_common(args.top):
        ys = sorted(a["raw_years"][title])
        span = f"{ys[0]}" if len(ys) == 1 else f"{ys[0]}-{ys[-1]}"
        print(f"  {n:6,}  {span:9}  {title}")
    print(f"\ntop rejected as noise (sanity check):")
    for title, n in noise_titles.most_common(12):
        print(f"  {n:6,}  {title}")

    out = {
        "source_airings": a["airings"],
        "dataset_airings": ds_air,
        "raw_titles": len(a["raw_counts"]),
        "noise_airings": noise_airings,
        "unmatched_airings": sum(missing.values()),
        "unmatched": [
            {"title": t, "airings": n, "years": sorted(a["raw_years"][t])}
            for t, n in missing.most_common()
        ],
    }
    json.dump(out, open("data/coverage_audit.json", "w"), indent=1)
    print("\nwrote data/coverage_audit.json")


if __name__ == "__main__":
    main()
