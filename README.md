# Teletoon Logbook

A searchable directory of everything logged on **Teletoon** in the CRTC
program logs between **1999 and 2015** — series, movies, specials and shorts,
each with run dates, episode counts, typical slot length and (where one exists)
a French title and a piece of artwork.

No backend: the whole directory is a static bundle with the data inlined at
build time, so it loads once and searches instantly.

## Where the data comes from

`https://archive.org/download/teletoon-english-crtc-logs-1999-2015` — the
English CRTC logs the channel filed, one archive per year. They are
machine-generated and messy: fixed-width-ish columns, season packs
(`Fugget About It Season 1 (1-13)`), traffic flags (`MUST NOT RUN`), semicolon
title forms, duplicated entries and truncated names all appear in the raw text.

Scripts in `scripts/` turn that into `src/data/catalogue.json`:

| script | what it does |
| --- | --- |
| `parse_logs.py` | Unpacks the yearly archives, reads both the `PGRTOON` and `PGRTOONR` record codes, merges season packs back onto their series, strips traffic flags and suffixes, and classifies each title (series / movie / special / short) from its airing count and typical slot length. |
| `enrich.py` | Looks each title up on Wikipedia (English and French) and Wikidata: French title, country, first-release year, genre, and an article image — accepted only when the candidate's labels or aliases actually match the logged title. |
| `fetch_art.py` | Mirrors the accepted images into `public/art/` so the common titles ship their own artwork instead of hot-linking Wikimedia. Resumable and rate-limited: re-run it to repair gaps. 450 of 779 are mirrored; the rest fall back to their `upload.wikimedia.org` URL and degrade to a monogram if that fails. |
| `build_site_data.py` | Emits `src/data/catalogue.json` — compact records plus the facet metadata the UI needs. |

Enrichment is deliberately conservative: a wrong thumbnail is worse than no
thumbnail, so a title only gets an article when the match clears a similarity
gate, and unmatched titles keep their monogram tile.

## Running it

```bash
npm install
npm run dev      # http://localhost:5173
npm run build    # static bundle in dist/
```

Rebuilding the data (needs the archives in `/tmp/zips`):

```bash
python3 scripts/parse_logs.py
python3 scripts/enrich.py
python3 scripts/fetch_art.py
python3 scripts/build_site_data.py
```

`qa-device.html` is a development aid: it frames the app at 390 × 800
(iPhone 14) and 360 × 800 (small Android) side by side so a desktop screenshot
shows both phone layouts at true scale. Mobile layout was additionally checked
by measuring rendered pixels (the detail sheet must span the full width with no
horizontal overflow) rather than by eye.

## How to use it

- **Search** matches titles, known variants, French titles, genres and tags.
  Accents and punctuation are ignored, so `telefrancais` finds `Téléfrançais`.
- **Type** chips filter series / movies / specials / shorts; the filter panel
  adds decade, typical slot length, when it aired (late night, after school,
  morning, weekend, retro, holiday), "French title known" and "Has artwork".
- **Sort** by most aired, A–Z, newest first or longest episodes.
- Every filter is a facet over the log itself, so the counts are real: 1,609
  titles, 977,727 airings, 1,037 with a French title, 779 with artwork
(450 mirrored locally, 329 hot-linked, the remainder monogram-only).
- A title's sheet lists its run, episode count, airing years and the external
  references (Wikipedia, Wikidata) that were used, so every claim is traceable.
- Title sheets are linkable: `#t=<id>` opens one directly.

## Accuracy

Airings, dates and slot lengths come straight from the logs and are as reliable
as the logs are. French titles, genres, countries, years and artwork come from
Wikipedia/Wikidata matching and are best-effort; the sheet shows which article
was matched, and titles with no confident match say so by omission.

## Visual and interaction QA

`qa-device.html`, `qa-measure.html` and `qa-flow.html` are dev-only pages served by
the Vite dev server; they are not part of the build.

- `qa-device.html` frames the app at 390 × 800 and 360 × 800. Pass `?hash=` /
  `?hash2=` (a hash fragment such as `q=scooby`) plus `?label=` / `?label2=` to
  frame a specific state side by side.
- `qa-measure.html` reports card geometry as JSON so a headless run can assert
  that titles, sub lines and badges line up across a row.
- `qa-flow.html?w=390` drives the real app in an iframe — types a query, opens a
  card, closes the sheet, opens the filters — and prints the state as JSON. It is
  the fallback when a screenshot is unavailable:

```bash
chromium --headless=new --no-sandbox --virtual-time-budget=25000 --dump-dom \
  "http://127.0.0.1:4100/preview/<project>/qa-flow.html?w=360" |
  python3 -c "import sys,re,html; print(html.unescape(re.search(r'<pre id=\"out\">(.*?)</pre>', sys.stdin.read(), re.S).group(1)))"
```

## Licence

MIT — see [LICENSE](LICENSE). Log data belongs to its source (the CRTC filings
as mirrored on the Internet Archive); article text and images belong to
Wikimedia contributors under their respective licences.

