#!/usr/bin/env python3
"""Resolve each title against Wikipedia/Wikidata.

For every title in data/titles.json this produces, in data/wiki.json:

    key -> {en, fr, thumb, url, country, year, genre, studio, lang}

  * en/fr     article titles (the French one doubles as the official French title)
  * thumb     article lead image, used as the directory thumbnail
  * country   country of origin from Wikidata P495
  * year      first release / inception (P571, else P580)
  * genre     first two Wikidata genres (P136)
  * studio    production company (P272 / P123)
  * lang      original language of production (P364)

Matching is deliberately conservative: a search hit is accepted only when its
article title shares most of its significant words with the log title, so an
entry never inherits another show's poster.
"""
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UA = "TeletoonDirectory/1.0 (personal research project; local analysis)"
STOP = {"the", "a", "an", "of", "and", "show", "series", "le", "la", "les", "de", "des", "du", "et"}
SIZE = 500
NOISE_FILE = re.compile(
    r"(commons-logo|wikiquote|wiktionary|wikibooks|wikisource|wikinews|wikiversity|"
    r"edit-clear|ambox|question_book|questionbook|symbol_|padlock|portal|star_|"
    r"flag_of|nuvola|gtk-|wikidata|disambig|red_pencil|icon|logo\.svg|"
    r"folder|magnify|searchtool|crystal_|emblem-|text-x-|applications-|"
    r"animation_disc|animation disc|blank_television|blank television|blank\.|"
    r"semi-protection|pp-|cscr-|featured|p_vip|sound_icon|video_icon|"
    r"people_icon|nuvola|questionmark|increase|decrease|steady)", re.I)
LANG_NAMES = {
    "Q1860": "English", "Q150": "French", "Q5287": "Japanese", "Q7979": "English",
}


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def toks(s: str) -> set[str]:
    return {w for w in norm(s).split() if len(w) > 1 and w not in STOP}


def overlap(a: str, b: str) -> float:
    ta, tb = toks(a), toks(b)
    return len(ta & tb) / len(ta) if ta and tb else 0.0


def get(url: str):
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=45) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                time.sleep(4 + attempt * 5)
                continue
            return {}
        except Exception:
            time.sleep(2 + attempt * 3)
    return {}


def wapi(lang: str, params: dict):
    return get("https://%s.wikipedia.org/w/api.php?%s" % (lang, urllib.parse.urlencode(params)))


def resolve(lang: str, title: str):
    """Best article for `title` on the given wiki, or None."""
    data = wapi(lang, {
        "action": "query", "format": "json", "formatversion": "2", "redirects": "1",
        "generator": "search", "gsrsearch": title, "gsrlimit": "4", "gsrnamespace": "0",
        "prop": "pageimages|langlinks|pageprops|images", "piprop": "thumbnail",
        "pithumbsize": str(SIZE), "lllimit": "max", "imlimit": "max",
    })
    pages = ((data or {}).get("query") or {}).get("pages") or []
    best, score = None, 0.0
    for p in pages:
        s = overlap(title, p.get("title", ""))
        if s > score:
            best, score = p, s
    if not best or score < 0.6:
        return None
    links = {ll["lang"]: ll["title"] for ll in best.get("langlinks") or []}
    files = [im["title"] for im in best.get("images") or []
             if im.get("title", "").lower().startswith("file:")
             and not NOISE_FILE.search(im["title"])]
    # posters and logos are jpg/png; svg hits are usually infobox placeholders
    files.sort(key=lambda f: f.lower().endswith(".svg"))
    return {
        "title": best["title"],
        "thumb": (best.get("thumbnail") or {}).get("source"),
        "files": files[:3],
        "langs": links,
        "qid": (best.get("pageprops") or {}).get("wikibase_item"),
        "url": "https://%s.wikipedia.org/wiki/%s" % (lang, urllib.parse.quote(best["title"].replace(" ", "_"))),
    }


def claim_qids(entity, prop):
    out = []
    for c in (entity.get("claims", {}).get(prop) or []):
        val = (((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") or {})
        if isinstance(val, dict) and val.get("id"):
            out.append(val["id"])
        elif isinstance(val, dict) and val.get("time"):
            out.append(val["time"])
    return out


def wd_entities(qids: list[str]):
    out = {}
    for i in range(0, len(qids), 45):
        chunk = qids[i:i + 45]
        url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({
            "action": "wbgetentities", "format": "json", "ids": "|".join(chunk),
            "props": "claims|labels", "languages": "en|fr",
        })
        data = get(url)
        out.update((data or {}).get("entities") or {})
        time.sleep(0.2)
    return out


def main():
    root = Path(__file__).resolve().parent.parent
    titles = json.loads((root / "data/titles.json").read_text())
    wanted = {}
    for t in titles:
        k = norm(t["title"])
        if k:
            wanted.setdefault(k, t["title"])

    resolved: dict[str, dict] = {}
    lock = threading.Lock()
    queue = sorted(wanted.items())
    done = {"n": 0}

    def work():
        while True:
            with lock:
                if not queue:
                    return
                key, title = queue.pop()
            hit = resolve("en", title) or resolve("fr", title)
            with lock:
                done["n"] += 1
                if hit:
                    resolved[key] = hit
                if done["n"] % 100 == 0:
                    print(f"  {done['n']}/{len(wanted)} resolved {len(resolved)}", flush=True)

    threads = [threading.Thread(target=work) for _ in range(6)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()

    qids = sorted({r["qid"] for r in resolved.values() if r.get("qid")})
    entities = wd_entities(qids)
    # second pass for the country / company / genre labels we will display
    refs = set()
    for ent in entities.values():
        for prop in ("P495", "P272", "P123", "P136", "P364"):
            refs.update(q for q in claim_qids(ent, prop) if q.startswith("Q"))
    label_map = {q: (e.get("labels", {}).get("en", {}) or {}).get("value", q)
                 for q, e in wd_entities(sorted(refs)).items()}

    # non-free posters are excluded from pageimages, so resolve them via imageinfo
    file_of = {}
    for key, hit in resolved.items():
        if not hit.get("thumb") and hit.get("files"):
            file_of[key] = hit["files"][0]
    thumbs = {}
    wanted_files = sorted(set(file_of.values()))
    print(f"imageinfo for {len(wanted_files)} fair-use files", flush=True)
    for i in range(0, len(wanted_files), 45):
        chunk = wanted_files[i:i + 45]
        data = get("https://%s.wikipedia.org/w/api.php?" % "en" + urllib.parse.urlencode({
            "action": "query", "format": "json", "formatversion": "2", "prop": "imageinfo",
            "iiprop": "url", "iiurlwidth": str(SIZE), "titles": "|".join(chunk)}))
        for p in ((data or {}).get("query") or {}).get("pages") or []:
            info = (p.get("imageinfo") or [{}])[0]
            url = info.get("thumburl") or info.get("url")
            if url:
                thumbs[p["title"]] = url
        time.sleep(0.2)

    out = {}
    for key, hit in resolved.items():
        ent = entities.get(hit.get("qid") or "", {})
        country = claim_qids(ent, "P495")[:1]
        genre = claim_qids(ent, "P136")[:2]
        studio = (claim_qids(ent, "P272") or claim_qids(ent, "P123"))[:1]
        lang = claim_qids(ent, "P364")[:1]
        date = (claim_qids(ent, "P571") or claim_qids(ent, "P580"))[:1]
        year = None
        if date and isinstance(date[0], str):
            m = re.match(r"[+-](\d{4})", date[0])
            year = int(m.group(1)) if m else None
        langs = hit.get("langs") or {}
        is_en = "//en.wikipedia.org/" in hit["url"]
        out[key] = {
            "en": hit["title"] if is_en else langs.get("en"),
            "fr": langs.get("fr") if is_en else hit["title"],
            "thumb": hit.get("thumb") or thumbs.get(file_of.get(key) or ""),
            "url": hit["url"],
            "country": label_map.get(country[0]) if country else None,
            "year": year,
            "genre": [label_map.get(g, g) for g in genre],
            "studio": label_map.get(studio[0]) if studio else None,
            "lang": label_map.get(lang[0]) if lang else None,
        }

    (root / "data/wiki.json").write_text(json.dumps(out, indent=0, sort_keys=True, ensure_ascii=False))
    with_thumb = sum(1 for v in out.values() if v["thumb"])
    print(f"resolved {len(out)}/{len(wanted)} titles; {with_thumb} with thumbnails; "
          f"{sum(1 for v in out.values() if v['fr'])} with French titles")


if __name__ == "__main__":
    main()
