#!/usr/bin/env python3
"""
Enrich the Teletoon catalogue with Wikipedia/Wikidata metadata.

  python3 scripts/enrich.py            # fill gaps (resumable)
  REFRESH=1 python3 scripts/enrich.py  # refetch every en-wiki page

Resolves the English Wikipedia article for every logged title, verifies through
Wikidata P31 that the article really is a series/film (so a 12-minute strip
cannot inherit a feature film's poster), and records French title, thumbnail,
country, year and genre.

Public API etiquette: one request at a time, >=0.45 s apart, 429-aware retries.
Every stage is cached in data/, so a re-run resumes where it stopped.

Outputs
  data/enrich_cache.json  per-title decision (also the resume cache)
  data/wiki.json          { "<record id>": decision }
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://en.wikipedia.org/w/api.php"
WD = "https://www.wikidata.org/w/api.php"
UA = ("teletoon-archive/1.0 (CRTC log catalogue enrichment; "
      "https://archive.org/details/teletoon-english-crtc-logs-1999-2015)")
CACHE = "data/enrich_cache.json"
PAGES = "data/enrich_pages.json"
SEARCH = "data/enrich_search.json"
CLAIMS = "data/enrich_claims.json"
LABELS = "data/enrich_labels.json"
INTITLE = "data/enrich_intitle.json"
OUT = "data/wiki.json"
TITLES = "data/titles.json"
MIN_GAP = 0.45
_last = [0.0]


def api(base, params, tries=6):
    params = dict(params)
    params.setdefault("format", "json")
    params.setdefault("formatversion", "2")
    url = base + "?" + urllib.parse.urlencode(params)
    for attempt in range(tries):
        gap = time.time() - _last[0]
        if gap < MIN_GAP:
            time.sleep(MIN_GAP - gap)
        _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                wait = float(e.headers.get("Retry-After") or 0) or (2 + 3 * attempt)
                print(f"  · throttled, {wait:.0f}s", file=sys.stderr)
                time.sleep(wait)
                continue
            print(f"  ! HTTP {e.code} {params.get('titles', '')[:50]}", file=sys.stderr)
            return {}
        except Exception as e:  # noqa: BLE001 - network flake
            print(f"  ! {e}", file=sys.stderr)
            time.sleep(1 + attempt)
    return {}


def chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def norm(s):
    s = (s or "").lower().replace("&", " and ")
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def base_title(t):
    return re.sub(r"\s*\([^)]*\)\s*$", "", t or "").strip()


def reorder(t):
    """'Fly Tales; The' -> 'The Fly Tales' (log files put the article last)."""
    m = re.match(r"^(.*?)\s*;\s*(the|a|an|les|la|le)$", t, re.I)
    if m:
        return f"{m.group(2)} {m.group(1)}".strip()
    return None


def strip_season(t):
    """'Inspector Gadget S1' -> 'Inspector Gadget'."""
    s = re.sub(r"\s*[\(\-:]?\s*(?:s|season\s*)\d{1,2}\s*[\)]?\s*$", "", t, flags=re.I)
    s = re.sub(r"\s*[\(\-:]\s*episodes?\b.*$", "", s, flags=re.I)
    s = s.strip(" -:;,")
    return s if s and s != t else None


def variants(name):
    """Search / matching variants of a logged title, best first."""
    out = []
    for base in (name, strip_season(name)):
        if not base:
            continue
        for v in (reorder(base), base, base + "!"):
            if v and norm(v) and norm(v) not in {norm(x) for x in out}:
                out.append(v)
    return out


def queries(name, rec_type):
    """Search queries for a logged title (the cache is keyed by query)."""
    kind = "film" if rec_type == "movie" else "animated series"
    base = strip_season(name) or name
    parts = [base]
    if ";" in base:
        parts.append(base.split(";")[0].strip())
    alt = reorder(base)
    if alt:
        parts.append(alt)
    out = []
    for p in parts:
        for q in (p, f"{p} {kind}"):
            if norm(q) and q not in out:
                out.append(q)
    return out


ARTICLES = {"the", "a", "an"}


def toks(s):
    return {t for t in norm(s).split() if t not in ARTICLES}


def stems(s):
    return {t[:6] for t in norm(s).split() if len(t) > 3}


def overlap(a, b):
    ta, tb = set(norm(a).split()), set(norm(b).split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta)


def save(path, obj):
    tmp = path + ".tmp"
    json.dump(obj, open(tmp, "w"), separators=(",", ":"), ensure_ascii=False)
    os.replace(tmp, path)


def load(path, default=None):
    if os.path.exists(path):
        return json.load(open(path))
    return {} if default is None else default


# ---------------------------------------------------------------- pages ----
def fetch_pages(names, store, refresh=False):
    need = [n for n in names if n and (refresh or n not in store)]
    for i, chunk in enumerate(chunks(need, 50), 1):
        data = api(API, {"action": "query", "redirects": 1,
                         "prop": "pageprops|pageimages|langlinks",
                         "piprop": "thumbnail", "pithumbsize": 500,
                         "pilicense": "any",   # posters are usually non-free
                         "lllang": "fr", "lllimit": 500,
                         "titles": "|".join(chunk)})
        q = data.get("query", {})
        alias = {}
        for n in q.get("normalized", []) + q.get("redirects", []):
            alias[n["from"]] = n["to"]
        pages = {p["title"]: p for p in q.get("pages", []) if "missing" not in p}
        for n in chunk:
            store[n] = pages.get(alias.get(n, n), {"missing": True})
    save(PAGES, store)
    return store


def search(title, limit=5):
    data = api(API, {"action": "query", "list": "search", "srsearch": title,
                     "srlimit": limit, "srnamespace": 0})
    return [h["title"] for h in data.get("query", {}).get("search", [])]


def intitle_hits(rec):
    """`intitle:` finds season-qualified articles a plain search buries."""
    base = strip_season(rec["title"]) or rec["title"]
    first = reorder(base) or base
    parts = [first]
    head = base.split(";")[0].strip()
    if head and head != first:
        parts.append(head)
    out = []
    for p in parts:
        for hit in search(f'intitle:"{p}"', 10):
            if hit not in out:
                out.append(hit)
    return out


def refresh_metadata(r):
    """Fetch P31/claims for every cached page and labels for what they cite."""
    qids = {p.get("pageprops", {}).get("wikibase_item")
            for p in r.pages.values() if p and not p.get("missing")}
    qids.discard(None)
    wd_claims(qids, r.claims)
    ref = set()
    for c in r.claims.values():
        for prop in ("P31", "P495", "P136", "P364"):
            ref |= {q for q in qvals(c, prop) if str(q).startswith("Q")}
    wd_labels(ref, r.labels)


# -------------------------------------------------------------- wikidata ----
def wd_claims(qids, store):
    need = [q for q in qids if q not in store]
    for chunk in chunks(need, 50):
        data = api(WD, {"action": "wbgetentities", "ids": "|".join(chunk),
                        "props": "claims"})
        for qid, ent in data.get("entities", {}).items():
            store[qid] = ent.get("claims", {})
    save(CLAIMS, store)
    return store


def wd_labels(qids, store):
    need = [q for q in qids if q not in store]
    for chunk in chunks(need, 50):
        data = api(WD, {"action": "wbgetentities", "ids": "|".join(chunk),
                        "props": "labels", "languages": "en"})
        for qid, ent in data.get("entities", {}).items():
            lab = ent.get("labels", {}).get("en", {}).get("value")
            if lab:
                store[qid] = lab
    save(LABELS, store)
    return store


def qvals(cl, prop):
    out = []
    for snak in cl.get(prop, []):
        dv = snak.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(dv, str):
            out.append(dv)
        elif isinstance(dv, dict):
            if "time" in dv:
                out.append(dv["time"])
            elif "id" in dv:
                out.append(dv["id"])
    return out


HARD = re.compile(r"(episode|character|soundtrack|album|person|human|band|"
                  r"company|disambiguation|season|list|song|magazine|attraction|"
                  r"park|channel|logo|comic|manga|novel|book|franchise)", re.I)
ACCEPT = re.compile(r"(series|anime|miniseries|mini-series|film|movie|"
                    r"special|short|telefilm|program)", re.I)
REJECT = re.compile(r"(episode|character|soundtrack|album|video game|"
                    r"comic|manga|novel|book|person|band|company|"
                    r"disambiguation|season|list|song|magazine|website|"
                    r"franchise|attraction|park|channel|logo)", re.I)


class Resolver:
    def __init__(self):
        self.pages = load(PAGES)
        self.search = load(SEARCH)
        self.claims = load(CLAIMS)
        self.labels = load(LABELS)
        self.cand = {}

    # -- candidate gathering -------------------------------------------------
    def seed(self, name, rec_type="series"):
        cs = list(variants(name))
        for q in queries(name, rec_type):
            for hit in self.search.get(q, []):
                if hit not in cs:
                    cs.append(hit)
        return cs

    def candidates(self, name, extra=(), rec_type="series"):
        cs = self.cand.get(name)
        if cs is None:
            cs = self.seed(name, rec_type)
            for e in extra:
                if norm(e) and norm(e) not in {norm(c) for c in cs}:
                    cs.append(e)
            self.cand[name] = cs
        return cs

    # -- classification ------------------------------------------------------
    def types(self, qid):
        return [self.labels.get(q, q) for q in qvals(self.claims.get(qid, {}), "P31")
                if str(q).startswith("Q")]

    def gate(self, qid):
        """Returns (kind, types) if the item is a series/film, else (None, types)."""
        tl = self.types(qid)
        hit = [x for x in tl if ACCEPT.search(x)]
        hard = [x for x in tl if HARD.search(x)]
        if hard or not hit:
            return None, tl
        return hit[0], tl

    def start_year(self, qid):
        c = self.claims.get(qid, {})
        ys = sorted(v[1:5] for v in qvals(c, "P571") + qvals(c, "P577")
                    + qvals(c, "P580") if v.startswith("+"))
        return int(ys[0]) if ys else None

    def ranked(self, rec, aliases=(), candidates=None):
        """Candidates that pass the P31 gate, best fit first."""
        name, rec_type = rec["title"], rec["type"]
        first = int(str(rec.get("first") or "9999")[:4])
        last = int(str(rec.get("last") or "1900")[:4])
        names = [name, *aliases]
        out = []
        pool = candidates if candidates is not None \
            else self.candidates(name, aliases, rec_type)
        for ct in pool:
            page = self.pages.get(ct) or {}
            if not page or page.get("missing"):
                continue
            qid = page.get("pageprops", {}).get("wikibase_item")
            if not qid or qid not in self.claims:
                continue
            kind, tl = self.gate(qid)
            soft = False
            if kind is None:
                if any("franchise" in x for x in tl):
                    kind, soft = "media franchise", True
                else:
                    continue
            base = base_title(ct)
            tb, tn = toks(base), toks(name)
            conf = "high" if any(tb == toks(v) for v in names) else "low"
            if conf == "low" and tb and (tb <= tn or tn <= tb or
                                         stems(base) & stems(name)):
                conf = "medium"
            if conf == "low" and overlap(name, ct) >= 0.6:
                conf = "medium"
            if conf == "low":
                continue
            is_film = bool(re.search(r"film|movie|telefilm", kind, re.I))
            if rec_type == "movie":
                if not is_film and conf != "high":
                    continue
            elif is_film and rec["airings"] > 150:
                continue
            score = 6.0 if conf == "high" else 3.0
            score += 3.0 if (rec_type == "movie") == is_film else -4.0
            if re.search(r"animat|anime|cartoon", kind, re.I):
                score += 1.0
            if soft:
                score -= 3.0
            year = self.start_year(qid)
            if year:
                if year > last:
                    score -= 8.0        # could not have aired in this window
                elif year > first + 1:
                    score -= 6.0        # began after the first logged airing
                elif first - 1 <= year <= last + 1:
                    score += 4.0
                else:
                    score += 1.5        # already running when the window opens
            score -= min(2.0, max(0, len(ct) - len(name) - 12) / 12)
            if score <= 0:
                continue
            out.append((score, ct, page, qid, kind, tl, conf))
        out.sort(key=lambda r: -r[0])
        return out

    def finish(self, qid, page, kind, tl, conf, rec):
        c = self.claims.get(qid, {})
        countries = [self.labels.get(q, q) for q in qvals(c, "P495")]
        genres = [self.labels.get(q, q) for q in qvals(c, "P136")]
        langs = [self.labels.get(q, q) for q in qvals(c, "P364")]
        years = [v[1:5] for v in qvals(c, "P571") + qvals(c, "P577")
                 + qvals(c, "P580") if v.startswith("+")]
        fr = next((l.get("title") for l in page.get("langlinks", [])
                   if l.get("lang") == "fr"), None)
        thumb = page.get("thumbnail", {}).get("source")
        p18 = qvals(c, "P18")
        if p18:
            thumb = ("https://commons.wikimedia.org/wiki/Special:FilePath/"
                     + urllib.parse.quote(p18[0].replace(" ", "_")) + "?width=480")
        if conf != "high":
            thumb = None  # never show a maybe-poster
        return {
            "match": page["title"], "qid": qid, "fr": fr, "thumb": thumb,
            "url": "https://en.wikipedia.org/wiki/"
                   + urllib.parse.quote(page["title"].replace(" ", "_")),
            "country": countries[0] if countries else None,
            "year": years[0] if years else None,
            "langs": langs[:2],
            "genre": genres[:2], "types": tl[:3], "kind": kind, "conf": conf,
            "airings_type": rec["type"],
        }


def refresh_thumbnails(store):
    """Pages cached before pilicense=any may be missing their poster."""
    need = [n for n, p in store.items()
            if p and not p.get("missing") and "thumbnail" not in p
            and not p.get("_thumb_checked")]
    print(f"  thumb refresh: {len(need)} pages", file=sys.stderr)
    for chunk in chunks(need, 50):
        data = api(API, {"action": "query", "redirects": 1,
                         "prop": "pageimages", "piprop": "thumbnail",
                         "pithumbsize": 500, "pilicense": "any",
                         "titles": "|".join(chunk)})
        q = data.get("query", {})
        alias = {}
        for n in q.get("normalized", []) + q.get("redirects", []):
            alias[n["from"]] = n["to"]
        pages = {p["title"]: p for p in q.get("pages", [])}
        for n in chunk:
            p = store.get(n)
            if not p:
                continue
            hit = pages.get(alias.get(n, n)) or {}
            if hit.get("thumbnail"):
                p["thumbnail"] = hit["thumbnail"]
            p["_thumb_checked"] = True
    save(PAGES, store)
    return store


def main():
    titles = json.load(open(TITLES))
    cache = load(CACHE)
    if os.environ.get("REDECIDE") == "1":
        cache = {}
    r = Resolver()
    todo = [t for t in titles if t["title"] not in cache]
    print(f"{len(titles)} titles · {len(cache)} cached · {len(todo)} pending",
          file=sys.stderr)
    if os.environ.get("THUMBS") == "1":
        refresh_thumbnails(r.pages)
    refresh = os.environ.get("REFRESH") == "1"

    # ---- round 0: variant titles + previously known search hits
    fetch_pages([c for t in todo for c in r.seed(t["title"], t["type"])],
                r.pages, refresh)
    for t in todo:
        r.candidates(t["title"], t.get("variants", [])[:2], t["type"])

    # ---- rounds: gate on what we have, search the rest, repeat
    for round_no in range(6):
        refresh_metadata(r)

        unresolved = [t for t in todo
                      if not r.ranked(t, t.get("variants", [])[:2])]
        print(f"round {round_no}: {len(unresolved)}/{len(todo)} unresolved",
              file=sys.stderr)
        if not unresolved:
            break

        searched, new_names = 0, []
        for t in unresolved:
            for q in queries(t["title"], t["type"]):
                if q in r.search:
                    continue
                r.search[q] = search(q)
                searched += 1
                if searched % 20 == 0:
                    save(SEARCH, r.search)
                    print(f"  searched {searched}", file=sys.stderr)
        save(SEARCH, r.search)
        if not searched:
            break
        for t in unresolved:
            r.cand.pop(t["title"], None)
            for hit in r.seed(t["title"], t["type"]):
                if hit not in r.pages:
                    new_names.append(hit)
        fetch_pages(new_names, r.pages)

    # ---- decide
    for i, t in enumerate(todo, 1):
        best = r.ranked(t, t.get("variants", [])[:2])
        if best:
            _, ct, page, qid, kind, tl, conf = best[0]
            rec = r.finish(qid, page, kind, tl, conf, t)
        else:
            rec = {"match": None}
        cache[t["title"]] = rec
        if i % 50 == 0:
            save(CACHE, cache)
            print(f"  decided {i}/{len(todo)}", file=sys.stderr)
    save(CACHE, cache)

    # ---- second pass: intitle search for what is still unresolved
    missing = [t for t in titles if not cache.get(t["title"], {}).get("match")]
    print(f"intitle pass: {len(missing)} unresolved", file=sys.stderr)
    if missing:
        it = load(INTITLE)
        for n, t in enumerate(missing, 1):
            if t["title"] not in it:
                it[t["title"]] = intitle_hits(t)
                if n % 25 == 0:
                    save(INTITLE, it)
                    print(f"  intitle {n}/{len(missing)}", file=sys.stderr)
        save(INTITLE, it)
        fresh = [h for hits in it.values() for h in hits if h not in r.pages]
        if fresh:
            fetch_pages(fresh, r.pages)
            refresh_metadata(r)
        for t in missing:
            pool = list(r.candidates(t["title"], t.get("variants", [])[:2],
                                      t["type"]))
            for h in it.get(t["title"], []):
                if h not in pool:
                    pool.append(h)
            best = r.ranked(t, t.get("variants", [])[:2], pool)
            if best:
                _, ct, page, qid, kind, tl, conf = best[0]
                cache[t["title"]] = r.finish(qid, page, kind, tl, conf, t)
        save(CACHE, cache)

    stat = {"high": 0, "medium": 0, "none": 0, "thumb": 0, "fr": 0, "year": 0}
    for t in titles:
        rec = cache.get(t["title"], {})
        if not rec.get("match"):
            stat["none"] += 1
            continue
        stat[rec.get("conf", "medium")] += 1
        stat["thumb"] += bool(rec.get("thumb"))
        stat["fr"] += bool(rec.get("fr"))
        stat["year"] += bool(rec.get("year"))
    print(json.dumps(stat, indent=1), file=sys.stderr)

    wiki = {t["id"]: cache[t["title"]] for t in titles
            if cache.get(t["title"], {}).get("match")}
    save(OUT, wiki)
    print(f"wrote {OUT}: {len(wiki)} records", file=sys.stderr)


if __name__ == "__main__":
    main()
