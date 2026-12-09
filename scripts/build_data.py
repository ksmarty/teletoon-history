#!/usr/bin/env python3
"""
Turn the raw Teletoon CRTC logs in /tmp/zips into the JSON dataset consumed by
the site.

  python3 scripts/build_data.py

Writes data/titles.json and data/meta.json.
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

# ---------------------------------------------------------------- noise ----
NOISE_RE = [
    re.compile(r"promo", re.I),                                  # RetroPromo-*, HDPromo-*
    re.compile(r"^(sp|id|hd|sd|ret|retro|gvt|x-?cub|bumper|squeeze|"
               r"cca|cub|cine|pub|int|spon|psa|heritage)[- ]", re.I),
    re.compile(r"^(you'?re watching|coming up|next on|stay tuned|tonight on)", re.I),
    re.compile(r"teletoon \(programming\)", re.I),
    re.compile(r"@"),
    re.compile(r"(saturday|sunday) morning movies?|morevember|extra awesome|"
               r"really awesome|3hrs|2hrs|1hr|movie marathon|marathon"),
    re.compile(r"\bpilot\b|\bmust air\b|\bfiller\b|\bsales promo\b|\binterstitial\b", re.I),
    re.compile(r"^(bonus|big ticket|block|blockbuster|countdown|double bill)[- ]", re.I),
    re.compile(r"(?:^|[- ])[a-z]{1,6}-v\d{2}-", re.I),
]
# Generic placeholder titles that say nothing about the programme.
NOISE_EXACT = {"shorts", "classic shorts", "toon shorts", "short", "cartoon",
               "cartoons", "unknown", "to be announced", "tba", "n/a"}
WS = re.compile(r"\s+")

FR_STOP = set("""le la les un une des du de et en au aux pour avec sur dans mon ma mes
ton ta ses ses qui que quoi comment pourquoi petit petite monde voyage aventure
aventures maison famille chanson chansons ecole ecole noel roi reine chat chien
nounours beau belle nuit jour temps vie amis amour magie magique heros histoire
histoires secret secrets grand grande pere mere frere soeur copain copine village
ville mer ciel fee dragon lutin sorciere chevalier princesse prince bande club
ile bonjour salut mange mangeurs manges fils fille enfants enfant reve reves
comment ca va voir voirlo""".split())
FR_DIACRITICS = re.compile(r"[àâäçéèêëîïôöùûüÿœæÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸŒÆ]")


def looks_french(title: str) -> float:
    t = title.lower()
    score = 0.0
    if FR_DIACRITICS.search(title):
        score += 0.7
    words = re.findall(r"[a-zà-ÿ']+", t)
    if words:
        hits = sum(1 for w in words if w in FR_STOP)
        score += min(0.6, 0.2 * hits)
        if words[0] in {"le", "la", "les", "un", "une", "mon", "ma", "mes", "au", "aux", "des"}:
            score += 0.15
    if " et " in f" {t} " and " and " not in f" {t} ":
        score += 0.1
    return max(0.0, min(1.0, score))


def is_noise(title: str) -> bool:
    t = title.strip()
    if len(t) < 2 or not re.search(r"[A-Za-z]", t):
        return True
    if t.lower().strip(" .") in NOISE_EXACT:
        return True
    for rx in NOISE_RE:
        if rx.search(t):
            return True
    return False


# Bits appended by the traffic department that are not part of a show name.
STRIP_RULES = [
    re.compile(r"\s*\((?:\d{1,3}\s*-\s*\d{1,3})\)\s*$"),          # (1-13)
    re.compile(r"\s*\(\s*(?:movie|movie night|seasonal [a-z]+|shorts?|"
               r"multi-format|post \d+|\d{1,2}(?::\d{2})?\s*(?:am|pm)?|"
               r"\d{1,3}\s*eps?|new)\s*\)\s*$", re.I),
    re.compile(r"\s*[-–]\s*(?:shorts?|5\s?min\.?|post \d+)\s*$", re.I),
    re.compile(r"\s*[-–]?\s*post\s*(?:\d{1,2}(?::\d{2})?\s*(?:am|pm)?|midnight|noon)\s*$", re.I),
    re.compile(r"\s+\d{1,3}\s*(?:am|pm)\s*$", re.I),
    re.compile(r"\s+multi-format\s*$", re.I),
    re.compile(r"\s+(?:shorts?|filler)\s*$", re.I),
    re.compile(r"\s+season\s*\d+\s*$", re.I),
    re.compile(r"\s+\d{1,4}\s*[ab]\s*$"),                          # "Chowder 26b"
    re.compile(r"\s+(?:19|20)\d\d\s*$"),
    re.compile(r"\s+\d{3,4}$"),
    re.compile(r"\s+\d{2}$"),
    # Season / episode-range packs: "Season 1-7 (2013/14)", "Season 1A",
    # "Season 6 (15 Min) (92-117)", truncated "(Episodes 99-14".
    re.compile(r"\s*[-,;]?\s*seasons?\s+[0-9ivxlc]+.*$", re.I),
    re.compile(r"\s*\(episodes?.*$", re.I),
    re.compile(r"\s*\(\s*(?:\d{1,3}\s*min|hd|sd)\s*\)\s*$", re.I),
    # Traffic-department warnings that got typed into the title field.
    re.compile(r"\s*[*(]?\s*(?:do not air|must not run|afternoon only|"
               r"pre-?school|extended|new eps?|do not (?:book|play|air)|"
               r"don'?t (?:book|play|air))\s*[)*!.]*\s*$", re.I),
]
# Trailing numbers that belong to a franchise name, not to an episode code.
NUMBERED_NAMES = {
    "ben", "12", "oz", "and", "5", "10", "3", "2", "1", "101", "yogi", "space",
    "storm", "hawks", "nine", "six", "class", "room", "series",
}
HOLIDAY = re.compile(
    r"\s*\((?:new years?|xmas|christmas|halloween|hal'?l?owe'?en|valentine'?s?|"
    r"thanksgiving|easter|mother'?s day|father'?s day|st\.? patrick'?s day|"
    r"april fools?|canada day|holiday|specials?)\)\s*$", re.I)


def clean_title(raw: str) -> str:
    t = html.unescape(raw).replace("\u2019", "'").replace("`", "'").replace("\x00", " ")
    t = t.replace(";;", "; ").replace("&amp;", "&")
    return WS.sub(" ", t).strip(" -–,;:")


INVERTED = re.compile(r"^(.*\S)\s*[,;]\s*(the|a|an)\s*$", re.I)
# "Classic Spider-Man Series The": the article was typed last without a
# comma. Only for multi-word stems, so "Who Is The" style names survive.
INVERTED_BARE = re.compile(r"^(\S+(?:\s+\S+)+)\s+(the|a|an)\s*$", re.I)
SEASON_PACK = re.compile(r"\s*[-,;]?\s*seasons?\s+[0-9ivxlc]+.*$", re.I)


def strip_qualifiers(t: str) -> str:
    """Remove traffic-department suffixes while keeping the original casing."""
    t = HOLIDAY.sub("", t)
    t = SEASON_PACK.sub("", t)
    # One loop for both jobs, and it runs to a fixed point: the traffic
    # department's "Name; The (post 4)" only becomes invertible *after* the
    # qualifier is gone, and doing the inversion once up front left
    # "Fly Tales; The" and "The Fly Tales" as two separate shows.
    prev = None
    while prev != t:
        prev = t
        m = INVERTED.match(t)
        if not m and len(t) < 46 and not re.search(r"\b(?:of|and|in|on|to|for|with|a|an)\s*$", t, re.I):
            # Not near the 50-char field limit and not a truncated phrase:
            # "Classic Spider-Man Series The" was typed with the article last.
            m = INVERTED_BARE.match(t)
        if m:
            t = f"{m.group(2).capitalize()} {m.group(1)}"
            continue
        for rx in STRIP_RULES:
            stripped = rx.sub("", t)
            if stripped != t:
                tail = t[len(stripped):]
                words = re.findall(r"[a-z0-9]+", stripped.lower())
                digits = re.findall(r"\d+", tail)
                if digits and words and words[-1] in NUMBERED_NAMES and len(digits[0]) <= 2:
                    continue
                t = stripped.strip(" -–,;:")
                break
    return WS.sub(" ", t).strip()


# Handful of duplicate spellings the traffic department used for one programme.
ALIASES = {
    "quads john callahan s": "john callahan s quads",
    "looney tunes classic eps": "looney tunes classic",
    "new scooby movies the": "the new scooby movies",
}


def base_key(title: str) -> str:
    t = strip_qualifiers(title).lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    t = WS.sub(" ", t).strip()
    return ALIASES.get(t, t)


def hms(tok: str) -> int:
    try:
        return int(tok[0:2]) * 3600 + int(tok[2:4]) * 60 + int(tok[4:6])
    except Exception:
        return 0


def parse_zips():
    zips = sorted(os.path.join(ZIP_DIR, f) for f in os.listdir(ZIP_DIR)
                  if f.lower().endswith(".zip"))
    for i, path in enumerate(zips, 1):
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                if not info.filename.lower().endswith((".txt", ".log")):
                    continue
                data = z.read(info).decode("latin-1", errors="replace")
                # Early files are CRLF, later ones LF-only (and some are one
                # giant line), so split on any line ending.
                for line in data.splitlines():
                    if len(line) < 133:
                        continue
                    code = line[0:8].strip()
                    if code not in ("PGRTOON", "PGRTOONR"):
                        continue
                    ds = line[9:15]
                    if not ds.isdigit():
                        continue
                    title = clean_title(line[33:83])
                    if is_noise(title):
                        continue
                    yy = int(ds[0:2])
                    year = 1900 + yy if yy > 50 else 2000 + yy
                    try:
                        date = dt.date(year, int(ds[2:4]), int(ds[4:6]))
                    except ValueError:
                        continue
                    start = hms(line[15:21])
                    dur = hms(line[27:33]) or (hms(line[21:27]) - start)
                    if dur <= 0:
                        continue
                    if dur > 6 * 3600:
                        continue
                    extra = WS.sub(" ", html.unescape(line[83:133])).strip()
                    yield title, extra, date, start, dur, code.endswith("R")
        if i % 40 == 0:
            print(f"  {i}/{len(zips)} zips", file=sys.stderr)


def blank():
    return {
        "variants": collections.Counter(),
        "episodes": set(),
        "months": collections.Counter(),
        "years": collections.Counter(),
        "channels": collections.Counter(),
        "durations": [],
        "airings": 0,
        "seconds": 0,
        "first": None,
        "last": None,
        "samples": [],
        "hours": collections.Counter(),
        "dows": collections.Counter(),
        "holiday": False,
    }


ARTICLES = {"the", "a", "an"}


def _canon(title: str) -> str:
    """Title with articles removed from both ends: "The Smurfs" and "Smurfs"
    are the same run of episodes typed two ways, "Batman" and "The Batman" are
    not (so this key only ever proposes a merge, it never forces one)."""
    w = re.sub(r"[^a-z0-9]+", " ", title.lower()).split()
    while w and w[0] in ARTICLES:
        w.pop(0)
    while w and w[-1] in ARTICLES:
        w.pop()
    return " ".join(w)


def merge_articles(recs):
    """Fold a stray spelling into the record that carries the show.

    Only when the article is the sole difference AND the stray accounts for at
    most 5% of the airings, which keeps genuinely different shows apart: the
    2005 "Batman" (2,375 airings) and the 2004 "The Batman" (1,374) stay
    separate, while a 5-airing "Untalkative Bunny" joins its 5,582-airing
    "The Untalkative Bunny"."""
    groups = collections.defaultdict(list)
    for key in recs:
        # group on the record key, not on the busiest raw variant: variants
        # carry suffixes like "(30)" or "(2007429)" that would split a group
        groups[_canon(key)].append(key)

    merged = {}
    for canon, keys in groups.items():
        if len(keys) < 2:
            continue
        keys.sort(key=lambda k: recs[k]["airings"], reverse=True)
        keep = keys[0]
        for k in keys[1:]:
            small, big = recs[k], recs[keep]
            share = small["airings"] / max(big["airings"], 1)
            contained = (
                small["first"] is not None
                and big["first"] is not None
                and big["first"] <= small["first"]
                and small["last"] <= big["last"]
            )
            disjoint = (
                small["first"] is not None
                and big["first"] is not None
                and (small["last"] < big["first"] or big["last"] < small["first"])
            )
            # A stray spelling is one of: rare overall; a short run inside the
            # other's window; or a short run on either side of it, the pattern
            # of a log that changed how it wrote the name (Goonies 2011-13 then
            # The Goonies 2014-15). Two shows that each hold their own audience
            # in the same years -- Batman 2,375 vs The Batman 1,374 -- keep
            # their own cards, which is why share is capped at 0.35.
            # Two short runs on opposite sides of a gap are one title the log
            # spelled differently after a break (Goonies 22 in 2011-13, The
            # Goonies 9 in 2014-15): merge whatever the split, as long as both
            # sides are small. A series with thousands of airings is never
            # treated this way, so Batman and The Batman stay apart.
            related = (
                disjoint and small["airings"] <= 40 and big["airings"] <= 400
            ) or (small["airings"] <= 40 and big["airings"] <= 40)
            if share > 0.05 and not (
                related
                or (share <= 0.35 and (contained or disjoint or small["airings"] <= 40))
            ):
                continue
            d = recs[k]
            keep_r = recs[keep]
            keep_r["variants"].update(d["variants"])
            keep_r["airings"] += d["airings"]
            keep_r["seconds"] += d["seconds"]
            keep_r["months"].update(d["months"])
            keep_r["years"].update(d["years"])
            keep_r["durations"].extend(d["durations"])
            keep_r["hours"].update(d["hours"])
            keep_r["dows"].update(d["dows"])
            keep_r["episodes"] |= d["episodes"]
            keep_r["holiday"] = keep_r["holiday"] or d["holiday"]
            for side in ("retro", "teletoon"):
                keep_r["channels"][side] = keep_r["channels"].get(side, 0) + d["channels"].get(side, 0)
            if d["first"] and (keep_r["first"] is None or d["first"] < keep_r["first"]):
                keep_r["first"] = d["first"]
            if d["last"] and (keep_r["last"] is None or d["last"] > keep_r["last"]):
                keep_r["last"] = d["last"]
            if len(keep_r["samples"]) < 400:
                keep_r["samples"].extend(d["samples"][: 400 - len(keep_r["samples"])])
            merged[k] = keep

    for k in merged:
        recs.pop(k, None)
    if merged:
        print(f"folded {len(merged)} stray article spellings", file=sys.stderr)
    return recs, merged


def main():
    recs = collections.defaultdict(blank)
    for title, extra, date, start, dur, retro in parse_zips():
        key = base_key(title)
        if not key:
            continue
        r = recs[key]
        r["variants"][WS.sub(" ", title)] += 1
        r["airings"] += 1
        r["seconds"] += dur
        r["months"][date.strftime("%Y-%m")] += 1
        r["years"][date.year] += 1
        r["channels"]["retro" if retro else "teletoon"] += 1
        r["durations"].append(dur)
        r["hours"][start // 3600] += 1
        r["dows"][date.weekday()] += 1
        if HOLIDAY.search(title):
            r["holiday"] = True
        if r["first"] is None or date < r["first"]:
            r["first"] = date
        if r["last"] is None or date > r["last"]:
            r["last"] = date
        if len(r["samples"]) < 400:
            r["samples"].append((date, start, dur, "retro" if retro else "teletoon", extra))
        m = re.search(r"(?:eps?\s*#?\s*:?\s*)(\d{1,4})\b", extra, re.I)
        if m:
            r["episodes"].add(m.group(1))

    recs, _ = merge_articles(recs)
    print(f"unique titles: {len(recs)}", file=sys.stderr)
    return recs


def classify(median_min, airings, years, total_minutes):
    if median_min >= 52:
        # a 55-minute title shown 1000 times is a cartoon block, not a film
        return "movie" if airings <= 120 else "series"
    if airings <= 6 and median_min >= 22:
        return "special"
    if median_min <= 6 and airings <= 40:
        return "short"
    return "series"


def main_out():
    recs = main()
    out = []
    for key, r in recs.items():
        raw_variants = [v for v, _ in r["variants"].most_common()]
        # pick the most common *cleaned* spelling as the display title
        clean_counts = collections.Counter()
        clean_examples = {}
        for v, c in r["variants"].items():
            cl = strip_qualifiers(v)
            if not cl:
                continue
            clean_counts[cl] += c
            clean_examples.setdefault(cl, v)
        if not clean_counts:
            continue
        title = max(clean_counts.items(), key=lambda kv: (kv[1], -len(kv[0])))[0]
        variants = [title] + [c for c, _ in clean_counts.most_common() if c != title][:6]
        durs = sorted(r["durations"])
        med = durs[len(durs) // 2] // 60
        mean = (sum(durs) / len(durs)) / 60
        airings = r["airings"]
        medn = statistics.median(durs) / 60
        typ = classify(medn, airings, r["years"], r["seconds"] / 60)
        years = sorted(r["years"])
        months = sorted(r["months"])
        dow = r["dows"]
        total_dow = sum(dow.values()) or 1
        weekend = (dow[5] + dow[6]) / total_dow
        late = sum(c for h, c in r["hours"].items() if h >= 22) / airings
        afternoon = sum(c for h, c in r["hours"].items() if 15 <= h < 19) / airings
        morning = sum(c for h, c in r["hours"].items() if h < 12) / airings
        retro_share = r["channels"]["retro"] / airings
        fr = looks_french(title)
        # language: the logs are the English service; a French title means the
        # programme was catalogued (and very likely aired) in French.
        langs = ["fr"] if fr >= 0.6 else (["en", "fr"] if fr >= 0.3 else ["en"])
        tags = []
        if medn <= 8:
            tags.append("shorts")
        if medn >= 52:
            tags.append("feature-length")
        if weekend >= 0.55:
            tags.append("weekend")
        if afternoon >= 0.45:
            tags.append("after-school")
        if morning >= 0.5:
            tags.append("morning")
        if late >= 0.35:
            tags.append("late-night")
        if retro_share >= 0.5:
            tags.append("retro")
        if years and years[0] <= 2000:
            tags.append("pre-2000")
        if airings >= 1500:
            tags.append("long-runner")
        if airings <= 3:
            tags.append("one-off")
        if r["holiday"]:
            tags.append("holiday")
        samples = sorted(r["samples"])[:60]
        # keep a spread: 5 earliest, 5 latest, plus 20 sampled across the run
        srt = sorted(r["samples"])
        step = max(1, len(srt) // 18)
        spread = srt[::step][:18]
        keep = {(s[0], s[1]) for s in srt[:4] + srt[-4:] + spread}
        sample_list = [
            f"{d.isoformat()} {st // 3600:02d}:{st % 3600 // 60:02d} {du // 60} {ch[0]}"
            for (d, st, du, ch, _x) in srt if (d, st) in keep
        ][:24]
        out.append({
            "id": re.sub(r"\s+", "-", key),
            "title": title,
            "variants": variants[:8],
            "type": typ,
            "langs": langs,
            "langScore": round(fr, 2),
            "channels": sorted(r["channels"]),
            "airings": airings,
            "episodes": len(r["episodes"]),
            "first": r["first"].isoformat(),
            "last": r["last"].isoformat(),
            "years": {str(y): c for y, c in sorted(r["years"].items())},
            "months": months,
            "minutes": round(r["seconds"] / 60),
            "median": round(medn, 1),
            "mean": round(mean, 1),
            "tags": tags,
            "samples": sample_list,
        })
    out.sort(key=lambda x: -x["airings"])
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "titles.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    meta = {
        "generated": dt.datetime.utcnow().isoformat() + "Z",
        "titles": len(out),
        "airings": sum(t["airings"] for t in out),
        "minutes": sum(t["minutes"] for t in out),
        "first": min(t["first"] for t in out),
        "last": max(t["last"] for t in out),
        "types": dict(collections.Counter(t["type"] for t in out)),
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    print(json.dumps(meta, indent=1))
    return out


if __name__ == "__main__":
    main_out()
