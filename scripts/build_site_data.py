#!/usr/bin/env python3
"""Fold data/titles.json + data/wiki.json into the app's catalogue.json.

  python3 scripts/build_site_data.py

Only the fields the directory actually renders are kept, so the bundle stays
small enough to ship as a static JSON import.
"""
import json
import os
import re

TITLES = "data/titles.json"
WIKI = "data/wiki.json"
THEMES = "data/themes.json"
ART = "data/art.json"
LUM = "data/art_lum.json"
OUT = "src/data/catalogue.json"

# Titles that are not programmes at all: the logs carry a few operator notes.
NOISE = re.compile(r"(must not run|do not run|^test\b)", re.I)

# Rights and batch flags ride along on otherwise real titles — "Beyblade V -
# Metal Masters (50% CDN)", "Scooby Doo (1-40) Renewal". Dropping the record
# lost a show that really aired, so the flag is peeled off the title instead.
FLAG = re.compile(r"\s*\(\s*\d+\s*%\s*[a-z]*\s*\)|\s*\(\s*cd\s*\)|\s+renewal\b", re.I)

# French Wikipedia disambiguates with a trailing qualifier — "Inspecteur Gadget
# (série télévisée d'animation, 1983)". Useful as a match signal, noise on a
# card, so trim it once the article is already accepted.
FR_NOISE = re.compile(
    r"\s*\((?:s[ée]rie|film|t[ée]l[ée]film|[ée]mission|dessin anim[ée]|programme)[^)]*\)\s*$",
    re.I,
)


def clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def aliases(t):
    """Alternate spellings the log used for this title (max four, de-duplicated).

    Search matches these too, so "telefrancais" finds Téléfrançais even when the
    accented form differs, and a show logged two ways stays one record.
    """
    seen = {clean(t["title"]).lower()}
    keep = []
    for v in t.get("variants") or []:
        v = clean(v)
        if not v or len(v) > 70 or v.lower() in seen:
            continue
        seen.add(v.lower())
        keep.append(v)
        if len(keep) >= 4:
            break
    return keep


def main():
    titles = json.load(open(TITLES))
    wiki = json.load(open(WIKI))
    themes = json.load(open(THEMES))["by_id"] if os.path.exists(THEMES) else {}
    art = json.load(open(ART)) if os.path.exists(ART) else {}
    lum = json.load(open(LUM)) if os.path.exists(LUM) else {}
    out = []
    for t in titles:
        title = clean(FLAG.sub("", t["title"]))
        if NOISE.search(title) or not title:
            continue
        w = wiki.get(t["id"]) or {}
        years = sorted(int(y) for y in (t.get("years") or {}))
        out.append({
            "id": t["id"],
            "title": title,
            "rawTitle": clean(t["title"]) if title != clean(t["title"]) else None,
            "alias": aliases(t),
            "type": t["type"],
            "airings": t["airings"],
            "episodes": t.get("episodes") or 0,
            "first": (t.get("first") or "")[:10],
            "last": (t.get("last") or "")[:10],
            "from": years[0] if years else None,
            "to": years[-1] if years else None,
            "minutes": t.get("minutes") or 0,
            "median": t.get("median") or 0,
            "mean": t.get("mean") or 0,
            "langs": t.get("langs") or [],
            "tags": t.get("tags") or [],
            "themes": themes.get(t["id"]) or [],
            "fr": FR_NOISE.sub("", clean(w.get("fr") or "")) or None,
            "wikipedia": w.get("match"),
            "url": w.get("url"),
            "thumb": art.get(t["id"]) or w.get("thumb") or None,
            "alum": lum.get(t["id"]),
            "remote": w.get("thumb") or None,
            "country": w.get("country"),
            "year": w.get("year"),
            "genre": w.get("genre") or [],
            "confidence": w.get("conf"),
            "y": [[int(y), int(t["years"][y])] for y in t.get("years") or {}],
            # months of the year this title was ever logged in, 1-12, so the
            # filter can answer "what aired in March?" without the full dates
            "m": sorted({int(mo[5:7]) for mo in t.get("months") or []}),
        })
    out.sort(key=lambda r: -r["airings"])
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as fh:
        json.dump(out, fh, separators=(",", ":"), ensure_ascii=False)
    size = os.path.getsize(OUT)
    thumbs = sum(1 for r in out if r["thumb"])
    fr = sum(1 for r in out if r["fr"])
    themed = sum(1 for r in out if r["themes"])
    print(f"{len(out)} records · {size/1024:.0f} KB · {thumbs} thumbs · {fr} french · {themed} themed")


if __name__ == "__main__":
    main()
