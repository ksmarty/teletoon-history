#!/usr/bin/env python3
"""Measure the artwork we mirrored, so the UI can pick a plate behind it.

Wordmark PNGs are usually white or pale yellow with transparency: dropped onto
a cream plate they vanish, so each image is graded here and the card chooses a
dark plate for light artwork and a light plate for dark artwork.

MIT licensed — see LICENSE.
"""

import json
import os
import sys

from PIL import Image

ART_DIR = "public/art"
OUT = "data/art_lum.json"


def luminance(path):
    """Average luminance (0-255) of the pixels that actually carry colour."""
    try:
        with Image.open(path) as im:
            im = im.convert("RGBA")
            im.thumbnail((64, 64))
            raw = im.tobytes()
            total = 0.0
            weight = 0
            for i in range(0, len(raw), 4):
                a = raw[i + 3]
                if a < 32:  # transparent padding says nothing about the artwork
                    continue
                total += 0.2126 * raw[i] + 0.7152 * raw[i + 1] + 0.0722 * raw[i + 2]
                weight += 1
            if not weight:
                return None
            return total / weight
    except Exception as exc:  # a broken download should not stop the pass
        print(f"  ! {path}: {exc}", file=sys.stderr)
        return None


def main():
    arts = json.load(open("data/art.json"))
    out = {}
    for tid, src in sorted(arts.items()):
        path = os.path.join("public", src.lstrip("/"))
        if not os.path.exists(path):
            continue
        lum = luminance(path)
        if lum is not None:
            out[tid] = round(lum)
    json.dump(out, open(OUT, "w"), separators=(",", ":"))
    light = sum(1 for v in out.values() if v > 150)
    print(f"{len(out)} images measured · {light} are light-on-light · wrote {OUT}")


if __name__ == "__main__":
    main()
