#!/usr/bin/env python3
"""Fetch poster/logo thumbnails from Wikipedia (French first, English fallback).

Two passes:
  1. exact article lookup (fast, safe);
  2. full-text search fallback, accepting a hit only when the article title
     shares most of its words with ours (so "Chowder" finds Chowder the
     cartoon, and "Downtown" does not grab an unrelated page).
Writes data/thumbs.json keyed by the normalised title key.
"""
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://{lang}.wikipedia.org/w/api.php"
UA = "TeletoonDirectory/1.0 (personal research project; contact: local)"
BATCH = 40
SIZE = 500
STOP = {"the", "a", "an", "of", "and", "show", "series", "le", "la", "les", "de", "des", "du"}


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def tokens(s: str) -> set[str]:
    return {w for w in norm(s).split() if w and w not in STOP and len(w) > 1}


def overlap(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta)


_lock = threading.Lock()
_counts = {"done": 0, "hits": 0}


def api(lang: str, params: dict):
    url = API.format(lang=lang) + "?" + urllib.parse.urlencode(params)
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                time.sleep(3 + attempt * 4)
                continue
            return {}
        except Exception:
            time.sleep(2 + attempt * 3)
    return {}


def exact(lang: str, batch: list[str]) -> dict[str, str]:
    """normalised-input -> image for exact article hits."""
    data = api(lang, {
        "action": "query", "format": "json", "formatversion": "2", "redirects": "1",
        "prop": "pageimages", "piprop": "thumbnail", "pithumbsize": str(SIZE),
        "titles": "|".join(batch),
    })
    q = (data or {}).get("query") or {}
    alias = {}
    for step in ("normalized", "redirects"):
        for item in q.get(step) or []:
            alias[norm(item["from"])] = norm(item["to"])
    found = {}
    for p in q.get("pages") or []:
        thumb = (p.get("thumbnail") or {}).get("source")
        if not thumb:
            continue
        target = norm(p["title"])
        keys = [k for k, v in alias.items() if v == target] or [target]
        for k in keys:
            found[k] = thumb
    return found


def search(lang: str, title: str) -> str | None:
    data = api(lang, {
        "action": "query", "format": "json", "formatversion": "2", "redirects": "1",
        "generator": "search", "gsrsearch": title, "gsrlimit": "4", "gsrnamespace": "0",
        "prop": "pageimages", "piprop": "thumbnail", "pithumbsize": str(SIZE),
    })
    pages = ((data or {}).get("query") or {}).get("pages") or []
    best, best_score = None, 0.0
    for p in pages:
        thumb = (p.get("thumbnail") or {}).get("source")
        if not thumb:
            continue
        score = overlap(title, p["title"])
        if score > best_score:
            best, best_score = thumb, score
    return best if best_score >= 0.6 else None


def worker(lang: str, queue: list[tuple[str, str]], out: dict, lock: threading.Lock):
    while True:
        with lock:
            if not queue:
                return
            key, title = queue.pop()
        if key in out:
            continue
        url = search(lang, title)
        with lock:
            _counts["done"] += 1
            if url and key not in out:
                out[key] = url
                _counts["hits"] += 1
            if _counts["done"] % 50 == 0:
                print(f"  {lang} searched {_counts['done']} (+{_counts['hits']})", flush=True)
        time.sleep(0.15)


def main():
    root = Path(__file__).resolve().parent.parent
    titles = json.loads((root / "data/titles.json").read_text())
    wanted: dict[str, str] = {}
    for t in titles:
        k = norm(t["title"])
        if k:
            wanted.setdefault(k, t["title"])

    found: dict[str, str] = {}
    print(f"titles to resolve: {len(wanted)}")

    for lang in ("fr", "en"):
        batch_keys = [k for k in wanted if k not in found]
        for i in range(0, len(batch_keys), BATCH):
            got = exact(lang, [wanted[k] for k in batch_keys[i:i + BATCH]])
            for k, v in got.items():
                if k in wanted and k not in found:
                    found[k] = v
            time.sleep(0.2)
        print(f"exact {lang}: {len(found)} total", flush=True)

    out = dict(found)
    lock = threading.Lock()
    for lang in ("fr", "en"):
        queue = [(k, wanted[k]) for k in wanted if k not in out]
        queue.reverse()
        print(f"search {lang}: {len(queue)} remaining", flush=True)
        threads = [threading.Thread(target=worker, args=(lang, queue, out, lock)) for _ in range(6)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        print(f"search {lang}: {len(out)} total", flush=True)

    (root / "data/thumbs.json").write_text(json.dumps(out, indent=0, sort_keys=True))
    print(f"wrote {len(out)} thumbnails ({len(out) * 100 // max(1, len(wanted))}% coverage)")


if __name__ == "__main__":
    main()
