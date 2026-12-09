#!/usr/bin/env python3
"""Mirror the catalogue's artwork into public/art/ so the site is self-contained.

Hot-linking Wikimedia is unreliable from inside a preview iframe (and the API
now appends utm_* analytics params to every URL), so each thumbnail is fetched
once and the catalogue is rewritten to point at the local copy.

MIT licensed, like the rest of this project.
"""

import json
import os
import random
import re
import sys
import time
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOGUE = os.path.join(ROOT, "src", "data", "catalogue.json")
ART_DIR = os.path.join(ROOT, "public", "art")
OUT = os.path.join(ROOT, "data", "art.json")
UA = "TeletoonArchive/1.0 (CRTC log index; educational research)"

EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/svg+xml": ".svg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}

lock = threading.Lock()
done = 0

# upload.wikimedia.org answers a burst with 429 + Retry-After: 10, which a
# parallel pool then collects on every request. Pace globally instead.
PACE = float(os.environ.get("ART_PACE", "0.45"))
_pace_lock = threading.Lock()
_last_call = [0.0]


def pace():
    with _pace_lock:
        wait = PACE - (time.time() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()


def clean(url):
    """Drop the utm_* tracking the Wikimedia API appends; keep ?width= for FilePath."""
    parts = urllib.parse.urlsplit(url)
    pairs = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(parts.query)
        if not k.startswith("utm_") and (k == "width" or "FilePath" not in parts.path)
    ]
    if "FilePath" not in parts.path:
        pairs = [(k, v) for k, v in pairs if k != "width"]
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(pairs), ""))


def fetch(record):
    global done
    rid = record["id"]
    url = clean(record.get("thumb") or "")
    if not url:
        return rid, None
    # an interrupted run leaves the bytes on disk but not in the manifest, so
    # reuse any file already named after this record instead of re-fetching it
    slug = re.sub(r"[^a-z0-9]+", "-", rid.lower()).strip("-")
    for ext in EXT.values():
        if os.path.exists(os.path.join(ART_DIR, slug + ext)):
            return rid, "/art/" + slug + ext
    try:
        body = None
        ctype = ""
        for attempt in range(8):
            pace()
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/*"})
                with urllib.request.urlopen(req, timeout=25) as resp:
                    ctype = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
                    body = resp.read()
                break
            except urllib.error.HTTPError as exc:
                body = None
                if exc.code in (429, 503):
                    # The server tells us how long to wait; obey it, then retry
                    # rather than writing the record off as unreachable.
                    try:
                        after = float(exc.headers.get("retry-after") or 0)
                    except (TypeError, ValueError):
                        after = 0
                    time.sleep(max(after, 3) + random.random() * 2)
                    continue
                if exc.code in (403, 404):
                    return rid, None
                time.sleep(1.5 * (attempt + 1))
            except Exception:
                body = None
                time.sleep(1.5 * (attempt + 1))
        if not body:
            return rid, None
        ext = EXT.get(ctype)
        if not ext or len(body) < 200:
            return rid, None
        name = re.sub(r"[^a-z0-9]+", "-", rid.lower()).strip("-") + ext
        with open(os.path.join(ART_DIR, name), "wb") as fh:
            fh.write(body)
        with lock:
            done += 1
            if done % 50 == 0:
                print(f"  {done} downloaded", flush=True)
        return rid, "/art/" + name
    except Exception:
        return rid, None


def main():
    os.makedirs(ART_DIR, exist_ok=True)
    records = json.load(open(CATALOGUE, encoding="utf-8"))
    with_art = [r for r in records if r.get("thumb")]
    existing = {}
    if os.path.exists(OUT):
        existing = json.load(open(OUT, encoding="utf-8"))
    # a local file that vanished should be fetched again
    existing = {k: v for k, v in existing.items() if os.path.exists(os.path.join(ROOT, "public", v.lstrip("/")))}
    todo = [r for r in with_art if r["id"] not in existing]
    print(f"{len(with_art)} thumbnails, {len(todo)} to fetch", flush=True)

    total = len(todo)
    workers = int(os.environ.get("ART_WORKERS", "3"))
    # as_completed, not pool.map: map yields in submission order, so one request
    # stuck in DNS resolution froze every manifest write behind it while the
    # other workers kept downloading. Unordered results record whatever lands.
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch, r) for r in todo]
        for i, fut in enumerate(as_completed(futures), 1):
            try:
                rid, path = fut.result(timeout=240)
            except Exception:
                continue
            if path:
                existing[rid] = path
            # persist as we go: a timeout near the end used to throw away every
            # download of the run, and the next start would redo all of it
            if i % 20 == 0 or i == total:
                with open(OUT, "w", encoding="utf-8") as fh:
                    json.dump(existing, fh, ensure_ascii=False, indent=0)
                print(f"  {i}/{total} resolved · {len(existing)} in manifest", flush=True)

    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(existing, fh, ensure_ascii=False, indent=0)
    print(f"mirrored {len(existing)} / {len(with_art)} -> {os.path.relpath(OUT, ROOT)}")


if __name__ == "__main__":
    sys.exit(main())
