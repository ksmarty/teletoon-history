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
| `fetch_art.py` | Mirrors the accepted images into `public/art/` so the common titles ship their own artwork instead of hot-linking Wikimedia. Resumable and rate-limited: re-run it to repair gaps. 450 of 760 are mirrored; the rest fall back to their `upload.wikimedia.org` URL and degrade to a monogram if that fails. |
| `tag_themes.py` | Tags what each title is *about* — Christmas, Halloween, Easter, Valentine's, space, superheroes, spooky, mystery, animals and so on — by matching word-boundary keywords in the logged titles, their variants and their French title, plus a pass over the Wikidata genres. The Wikipedia article title is deliberately *not* searched: a neighbour article ("Howl-oween" resolving to the Easter special) would otherwise mislabel a cartoon. |
| `build_data.py` | Assembles `data/titles.json`: merges season packs, strips traffic flags, classifies each title, and folds the log's stray spellings of one name ("Fly Tales; The" and "The Fly Tales") onto the busiest record. Only a record that differs by a bare article is folded, and only when it is plainly the same thing — rare overall, a short run inside the other's window, or a short run on either side of a gap. Two series that each hold their own audience, like *Batman* and *The Batman*, keep their own cards. |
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
python3 scripts/tag_themes.py
python3 scripts/build_site_data.py
```

## Deploying

`vercel.json` is included: import the repository into Vercel and it builds with
`npm run build` and serves `dist/`. The rewrite keeps unknown paths on
`index.html` while bypassing `/art/*` and `/assets/*`, which are served with a
one-year immutable cache header. Any static host works the same way — the app is
a single HTML file plus `assets/` and `art/`.

## How to use it

- **Search** matches titles, known variants, French titles, genres and tags.
  Accents and punctuation are ignored, so `telefrancais` finds `Téléfrançais`.
- **Type** chips filter series / movies / specials / shorts; the filter panel
  adds decade, typical slot length, when it aired (late night, after school,
  morning, weekend, retro, holiday), **month of the year** (aired in January,
  in December, …), "French title known" and "Has artwork". A title that has run
  in March and in December matches both months, which is how the seasonal
  cartoons surface.
- **What it's about** tags the content rather than the slot: Christmas,
  Halloween, Easter, Valentine's, space & robots, fantasy, animals, superheroes,
  spooky, mystery, sports, music and so on. The **Holiday** chip is a union of
  the four dated holidays, so one tap finds all 89 holiday titles. 795 of 1,585
  titles carry at least one theme; the rest are plain.
- The grid loads a page at a time: approaching the bottom pulls the next 48
  cards, images are `loading="lazy"`, and the button underneath stays as the
  labelled fallback for browsers without `IntersectionObserver`.
- **Sort** by most aired, A–Z, newest first or longest episodes.
- Every filter is a facet over the log itself, so the counts are real: 1,585
  titles, 977,755 airings, 1,016 with a French title, 760 with artwork
(450 mirrored locally, 329 hot-linked, the remainder monogram-only).
- A title's sheet lists its run, episode count, airing years and the external
  references (Wikipedia, Wikidata) that were used, so every claim is traceable.
- Title sheets are linkable: `#t=<id>` opens one directly, and the whole view
  state lives in the hash (`#q=…&type=movie&tag=christmas&theme=…&m=12&filters=1`),
  so a filtered search can be pasted into a message and reopened exactly.
- On a phone the sheet is dragged down to close: the drag has resistance past
  40 px, is painted straight to the element inside a `requestAnimationFrame`
  rather than through React state (a re-render per touchmove made it stutter),
  and a flick past 80 px animates it off-screen. Scrolling inside the sheet
  takes priority until it reaches the top.
- The sheet header is a sticky, opaque strip holding the grip and the close
  button, so a long run history scrolls underneath it instead of clipping
  against it, and the close button never leaves the screen.

## Accuracy

Airings, dates and slot lengths come straight from the logs and are as reliable
as the logs are. French titles, genres, countries, years and artwork come from
Wikipedia/Wikidata matching and are best-effort; the sheet shows which article
was matched, and titles with no confident match say so by omission.

## Mobile and visual QA

Layout was checked at 360, 390, 430, 768 and 1280 px wide. Because a headless
screenshot was not always available, the checks that matter are asserted
against the rendered DOM and its computed styles instead of by eye:

- no horizontal overflow (document `scrollWidth` equals `clientWidth` at every
  width — 375 = 375 at 390 px);
- the sticky header stays compact on a phone (140 px: brand, search field and
  type chips) and the first content row starts 8 px into the page;
- `main` padding drops to `12px / 18px + safe-area` under 560 px so neither end
  of the page carries dead space;
- the filter sheet, the theme chips and the detail sheet's rows are read back
  from the real DOM, so a broken facet fails the check rather than looking fine
  in a picture;
- infinite scroll is proven by scrolling an embedded frame to the bottom and
  counting cards: 48 on first paint, 576 after fourteen scrolls.

The throwaway harnesses used for those runs are not committed.

## Licence

MIT — see [LICENSE](LICENSE). Log data belongs to its source (the CRTC filings
as mirrored on the Internet Archive); article text and images belong to
Wikimedia contributors under their respective licences.

