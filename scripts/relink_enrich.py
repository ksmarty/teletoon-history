#!/usr/bin/env python3
"""Re-key the enrichment sidecars after the parser merges two spellings of a show.

    python3 scripts/relink_enrich.py data/titles.old.json

`data/wiki.json`, `data/themes.json`, `data/art.json` and `data/art_lum.json` are
keyed by record id, which is the normalised title. When build_data.py learns a
new equivalence (\"Fly Tales; The\" is \"The Fly Tales\"), the surviving record has
a different id and would silently lose its Wikipedia match, French title, theme
tags and mirrored artwork. This copies each old entry onto the new id, keeping
the richest one when several old ids collapse into one.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_data as bd  # noqa: E402

FILES = ["data/wiki.json", "data/themes.json", "data/art.json", "data/art_lum.json"]
OLD = sys.argv[1] if len(sys.argv) > 1 else "data/titles.old.json"


def new_id(title):
    return bd.base_key(title).replace(" ", "-")


def main():
    old = json.load(open(OLD))
    new = json.load(open("data/titles.json"))
    new_ids = {t["id"] for t in new}
    new_air = {t["id"]: t["airings"] for t in new}

    canon = {}
    if hasattr(bd, "_canon"):
        canon_best = {}
        for t in sorted(new, key=lambda t: -t["airings"]):
            canon_best.setdefault(bd._canon(t["id"]), t["id"])
        canon = canon_best

    # every old id -> the new id its title now normalises to
    moved = {}
    for t in old:
        nid = new_id(t["title"])
        if nid in new_ids and nid != t["id"]:
            moved[t["id"]] = nid
        elif nid not in new_ids and canon:
            # the record was folded into a busier spelling of the same name,
            # so its own id is gone: follow the article-insensitive key
            target = canon.get(bd._canon(t["id"]))
            if target and target != t["id"]:
                moved[t["id"]] = target

    print(f"{len(moved)} record ids remapped by the merge")
    for k, v in sorted(moved.items()):
        print(f"  {k} -> {v}")

    for path in FILES:
        if not os.path.exists(path):
            continue
        data = json.load(open(path))

        def entries(d):
            return d.get("by_id", d) if isinstance(d, dict) else d

        body = entries(data)
        added = 0
        for oid, nid in moved.items():
            if oid not in body:
                continue
            # a merge can fold several old ids into one; keep the busiest
            if nid in body and new_air.get(oid, 0) <= new_air.get(nid, 0):
                continue
            body[nid] = body[oid]
            added += 1
        json.dump(data, open(path, "w"), ensure_ascii=False, indent=0)
        print(f"{path}: {added} entries re-keyed")


if __name__ == "__main__":
    main()
