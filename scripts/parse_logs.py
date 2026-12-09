#!/usr/bin/env python3
"""
Parse Teletoon CRTC broadcast logs (archive.org item
teletoon-english-crtc-logs-1999-2015) into an aggregated, searchable dataset.

Log line layout (192 chars, CRLF):
    [0:8]    record type   e.g. "PGRTOON ", "PGRTOONR", "COMTOON ", "PRCTOON"
    [9:15]   date YYMMDD
    [15:21]  start HHMMSS
    [21:27]  end   HHMMSS
    [27:33]  duration HHMMSS
    [33:83]  title (50 chars)
    [83:133] episode / description field
    [133:]   source codes

Only programme records (PGRTON / PGRTOONR) are kept; commercials, promos,
PSAs and station IDs are dropped. Output: data/titles.json + data/meta.json
"""
import collections
import datetime as dt
import html
import json
import os
import re
import statistics
import sys
import zipfile

ZIP_DIR = os.environ.get("ZIP_DIR", "/tmp/zips")
OUT_DIR = os.environ.get("OUT_DIR", "data")

# ---------- noise filters -------------------------------------------------
# Titles that are clearly not programmes: promos, ad blocks, interstitials,
# station IDs and bilingual continuity announcements.
NOISE_PREFIXES = (
    "promo", "retropromo", "cca-", "cub-", "psa", "sponsor", "you're watching",
    "coming up", "next on", "stay tuned", "teletoon (programming)",
)
NOISE_CONTAINS = (
    "commercial", "advert", "bumper", "ident", "line-up", "lineup",
)
# Suffixes that are programming, not part of the show name.
TAG_SUFFIX = re.compile(r"\s*[-–]\s*(shorts?|5min\.?|short specials)\s*$", re.I)
HOLIDAY = re.compile(r"\s*\((new years?|xmas|christmas|halloween|valentine'?s?|"
                     r"thanksgiving|easter|mother'?s day|father'?s day|"
                     r"st\.? patrick'?s day|april fools?|canada day)\)\s*$", re.I)
TRAILING_NOISE = re.compile(r"\s*[-–]\s*(part\s+[ivxlcdm]+|\d+)\s*$", re.I)
WS = re.compile(r"\s+")

# ---------- French / English language heuristics --------------------------
FR_STOPWORDS = {
    "le", "la", "les", "un", "une", "des", "du", "de", "et", "en", "au", "aux",
    "pour", "avec", "sur", "dans", "mon", "ma", "mes", "ton", "ta", "ses",
    "qui", "que", "quoi", "comment", "pourquoi", "petit", "petite", "monde",
    "voyage", "aventure", "aventures", "maison", "famille", "chanson",
    "chansons", "école", "ecole", "noël", "noel", "roi", "reine", "chat",
    "chien", "nounours", "beau", "belle", "nuit", "jour", "temps", "vie",
    "amis", "amour", "magie", "magique", "héros", "heros", "histoire",
    "histoires", "secret", "secrets", "grand", "grande", "père", "pere",
    "mère", "mere", "frère", "soeur", "copain", "copine", "village", "ville",
    "mer", "ciel", "fée", "fee", "dragon", "lutin", "sorcière", "sorciere",
    "chevalier", "princesse", "prince", "bande", "club", "île", "ile",
}
FR_SUFFIXES = ("-la-", " et ", " à ", " d'", " l'", "ée", "és", "ant", "eur")
FR_DIACRITICS = re.compile(r"[àâäçéèêëîïôöùûüÿœæÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸŒÆ]")


def looks_french(title: str) -> float:
    """Score 0..1 that a title is French."""
    t = title.lower()
    score = 0.0
    if FR_DIACRITICS.search(title):
        score += 0.65
    words = re.findall(r"[a-zà-ÿ']+", t)
    if words:
        hits = sum(1 for w in words if w in FR_STOPWORDS)
        score += min(0.55, 0.22 * hits)
        if words[0] in {"le", "la", "les", "un", "une", "mon", "ma", "mes", "au", "aux", "des"}:
            score += 0.15
    if " et " in f" {t} " and not any(w in t for w in ("and", "the")):
        score += 0.12
    return max(0.0, min(1.0, score))


# ---------- parsing -------------------------------------------------------
def clean_title(raw: str) -> str:
    t = html.unescape(raw).replace("\u2019", "'").replace("`", "'")
    t = t.replace("\x00", " ")
    t = WS.sub(" ", t).strip(" -–,;")
    return t


def canonical_key(title: str) -> str:
    t = HOLIDAY.sub("", title)
    t = TAG_SUFFIX.sub("", t)
    t = TRAILING_NOISE.sub("", t)
    t = t.lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return WS.sub(" ", t).strip()


def is_noise(title: str) -> bool:
    t = title.lower()
    if not t or len(t) < 2:
        return True
    if t.startswith(NOISE_PREFIXES):
        return True
    if any(c in t for c in NOISE_CONTAINS):
        return True
    if "@" in t or t.count("-") >= 3:  # promo blocks stack "-" separated slots
        return True
    if re.fullmatch(r"[\d\W]+", t):
        return True
    return False


def hms(tok: str) -> int:
    try:
        return int(tok[0:2]) * 3600 + int(tok[2:4]) * 60 + int(tok[4:6])
    except Exception:
        return 0


def parse_zip(path):
    try:
        z = zipfile.ZipFile(path)
    except Exception:
        return
    for info in z.infolist():
        if not info.filename.lower().endswith(".txt"):
            continue
        data = z.read(info).decode("latin-1", errors="replace")
        for line in data.split("\r\n"):
            if len(line) < 133:
                continue
            code = line[0:8].strip()
            if code not in ("PGRTOON", "PGRTOONR"):
                continue
            date_s = line[9:15]
            if not (date_s.isdigit() and len(date_s) == 6):
                continue
            title = clean_title(line[33:83])
            if is_noise(title):
                continue
            extra = line[83:133].strip()
            extra = WS.sub(" ", html.unescape(extra))
            yy = int(date_s[0:2])
            year = 1900 + yy if yy > 50 else 2000 + yy
            try:
                date = dt.date(year, int(date_s[2:4]), int(date_s[4:6]))
            except ValueError:
                continue
            start = hms(line[15:21])
            dur_tok = line[27:33]
            dur = hms(dur_tok) or (hms(line[21:27]) - start)
            if dur <= 0:
                dur = 30 * 60
            channel = "retro" if code.endswith("R") else "teletoon"
            yield title, extra, date, start, dur, channel


def main():
    zips = sorted(
        os.path.join(ZIP_DIR, f) for f in os.listdir(ZIP_DIR) if f.lower().endswith(".zip")
    )
    if not zips:
        sys.exit(f"no zips in {ZIP_DIR}")

    recs = collections.defaultdict(lambda: {
        "variants": collections.Counter(),
        "episodes": set(),
        "months": collections.Counter(),
        "years": collections.Counter(),
        "channels": collections.Counter(),
        "durations": [],
        "airings": 0,
        "minutes": 0,
        "first": None,
        "last": None,
        "samples": [],
        "days": collections.Counter(),
        "hours": collections.Counter(),
        "dows": collections.Counter(),
    })

    total_lines = 0
    for i, z in enumerate(zips, 1):
        for title, extra, date, start, dur, channel in parse_zip(z):
            total_lines += 1
            key = canonical_key(title)
            if not key:
                continue
            r = recs[key]
            r["variants"][title] += 1
            r["airings"] += 1
            r["minutes"] += dur / 60.0
            r["months"][date.strftime("%Y-%m")] += 1
            r["years"][date.year] += 1
            r["channels"][channel] += 1
            r["durations"].append(dur)
            r["first"] = date if r["first"] is None or date < r["first"] else r["first"]
            r["last"] = date if r["last"] is None or date > r["last"] else r["last"]
            r["hours"][start // 3600] += 1
            r["dows"][date.weekday()] += 1
            m = re.match(r"(?:EPS?\s*#?\s*|EP\s*:?\s*)(\S.*)$", extra, re.I)
            if m:
                r["episodes"].add(m.group(1).strip()[:24])
            if len(r["samples"]) < 40:
                r["samples"].append((date, start, dur, channel, extra))
        if i % 40 == 0:
            print(f"  parsed {i}/{len(zips)} zips", file=sys.stderr)

    print(f"programme records: {total_lines}, unique titles: {len(recs)}", file=sys.stderr)
    return recs, total_lines


if __name__ == "__main__":
    recs, _ = main()
    print("ok")
