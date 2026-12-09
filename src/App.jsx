import React, { useEffect, useMemo, useRef, useState } from "react";
import DATA from "./data/catalogue.json";

/* ------------------------------------------------------------------ data -- */

const TOTAL_AIRINGS = DATA.reduce((n, r) => n + r.airings, 0);
const TYPE_LABEL = { series: "Series", movie: "Movie", special: "Special", short: "Short" };
const TYPE_ORDER = ["all", "series", "movie", "special", "short"];

const RUNTIMES = [
  { id: "all", label: "Any length" },
  { id: "tiny", label: "Under 6 min", test: (m) => m > 0 && m < 6 },
  { id: "eleven", label: "6–15 min", test: (m) => m >= 6 && m < 15 },
  { id: "half", label: "15–30 min", test: (m) => m >= 15 && m < 30 },
  { id: "hour", label: "30–60 min", test: (m) => m >= 30 && m < 60 },
  { id: "film", label: "60 min +", test: (m) => m >= 60 },
];

const SLOT_TAGS = [
  { id: "late-night", label: "Late night" },
  { id: "after-school", label: "After school" },
  { id: "morning", label: "Morning" },
  { id: "weekend", label: "Weekend" },
  { id: "retro", label: "Retro" },
  { id: "holiday", label: "Holiday" },
];

/* Content themes: what a title is *about*, as opposed to the slot tags above,
   which record *when* it aired. "Holiday" is a union of the four dated holidays
   so one tap finds every Christmas, Halloween, Easter and Valentine's title. */
const THEME_LABEL = {
  christmas: "Christmas",
  halloween: "Halloween",
  easter: "Easter",
  valentines: "Valentine's",
  summer: "Summer",
  school: "School",
  sports: "Sports",
  music: "Music",
  space: "Space & robots",
  fantasy: "Fantasy & magic",
  animals: "Animals",
  superhero: "Superheroes",
  pirates: "Pirates & ninjas",
  food: "Food",
  mystery: "Mystery & spies",
  horror: "Spooky & monsters",
  anime: "Anime",
  western: "Westerns",
  toys: "Toys & games",
  fairytale: "Fairy tales",
};

const HOLIDAY = new Set(["christmas", "halloween", "easter", "valentines"]);
const isHoliday = (r) => (r.themes || []).some((t) => HOLIDAY.has(t));

const THEME_COUNTS = (() => {
  const c = {};
  DATA.forEach((r) => (r.themes || []).forEach((t) => (c[t] = (c[t] || 0) + 1)));
  return c;
})();

/* A chip that finds one title is noise, so thin themes stay out of the panel. */
const THEMES = [
  { id: "holiday", label: "Holiday", count: DATA.filter(isHoliday).length },
  ...Object.keys(THEME_LABEL)
    .filter((id) => (THEME_COUNTS[id] || 0) >= 3)
    .sort((a, b) => THEME_COUNTS[b] - THEME_COUNTS[a])
    .map((id) => ({ id, label: THEME_LABEL[id], count: THEME_COUNTS[id] })),
];

const themeWords = (r) =>
  (r.themes || [])
    .map((t) => THEME_LABEL[t] || t)
    .concat(isHoliday(r) ? ["holiday", "holidays"] : []);

const SORTS = [
  { id: "airings", label: "Most aired" },
  { id: "az", label: "A–Z" },
  { id: "recent", label: "Newest first" },
  { id: "longest", label: "Longest episodes" },
];

const PAGE = 48;

const deaccent = (s) =>
  (s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

/* artwork paths are stored absolute ("/art/x.png"); the bundle is served from
   a sub-path, so resolve them against Vite's base and leave remote URLs alone */
const ASSET = (p) => (!p ? null : /^https?:/i.test(p) ? p : import.meta.env.BASE_URL + p.replace(/^\/+/, ""));

const BY_ID = new Map(DATA.map((r) => [r.id, r]));

const KEYS = new Map(
  DATA.map((r) => [
    r.id,
    deaccent(
      [
        r.title,
        ...(r.alias || []),
        r.fr,
        r.wikipedia,
        r.country,
        r.type,
        ...(r.tags || []),
        ...(r.genre || []),
        ...themeWords(r),
      ]
        .filter(Boolean)
        .join(" · ")
    ),
  ])
);

const nf = new Intl.NumberFormat("en-CA");
const fmt = (n) => nf.format(n || 0);

const years = (r) =>
  r.from === r.to || !r.to ? `${r.from ?? "—"}` : `${r.from}–${String(r.to).slice(2)}`;

const runtime = (r) => {
  const m = Math.round(r.median);
  return m ? `${m} min` : "run time unknown";
};

/* Deterministic colour per record so a missing poster still looks intentional. */
function hue(id) {
  let h = 0;
  for (let i = 0; i < id.length; i += 1) h = (h * 31 + id.charCodeAt(i)) % 360;
  return h;
}

function monogram(title) {
  return title
    .replace(/[^\p{L}\p{N} ]/gu, " ")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0])
    .join("")
    .toUpperCase();
}

/* ----------------------------------------------------------------- icons -- */

const Icon = ({ children, size = 16 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
    {children}
  </svg>
);

const SearchIcon = () => (
  <Icon size={18}>
    <circle cx="11" cy="11" r="7" stroke="currentColor" strokeWidth="1.8" />
    <path d="m16.4 16.4 4.1 4.1" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
  </Icon>
);

const CloseIcon = () => (
  <Icon size={18}>
    <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
  </Icon>
);

const ExternalIcon = () => (
  <Icon size={14}>
    <path
      d="M14 4h6v6M20 4l-8 8M10 5H6a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-4"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </Icon>
);

/* ------------------------------------------------------------------ card -- */

const Badge = ({ children, tone = "" }) => (
  <span className={`badge ${tone}`}>{children}</span>
);

const Thumb = ({ r, size = "card" }) => {
  const [state, setState] = useState(r.thumb ? "loading" : "none");
  return (
    <div
      className={`thumb ${size} ${state === "ok" ? "has-img" : ""}`}
      style={{ "--h": hue(r.id) }}
      data-lum={typeof r.alum === "number" ? (r.alum > 150 ? "light" : "dark") : undefined}
    >
      <span className="mono">{monogram(r.title)}</span>
      {r.thumb && state !== "fail" ? (
        <img
          src={ASSET(r.thumb)}
          alt=""
          decoding="async"
          loading="lazy"
          className={state === "ok" ? "on" : ""}
          onLoad={() => setState("ok")}
          onError={() => setState("fail")}
        />
      ) : null}
    </div>
  );
};

/* The badge row already says what kind of record this is, so the sub line is
   reserved for what the badges cannot carry: the French title first, then the
   genre. Repeating "Series" underneath the SERIES badge read as a duplicate. */
function cardSub(r) {
  if (r.fr && r.fr !== r.title) return r.fr;
  if (r.year) return String(r.year);
  if (r.wikipedia && r.wikipedia !== r.title) return r.wikipedia;
  return "";
}

const Card = ({ r, onOpen }) => (
  <button className="card" onClick={() => onOpen(r)} aria-label={`${r.title} details`}>
    <Thumb r={r} />
    <div className="card-body">
      <h3>{r.title}</h3>
      <p className="card-sub">{cardSub(r)}</p>
      <div className="badges">
        <Badge tone={`t-${r.type}`}>{TYPE_LABEL[r.type]}</Badge>
        <Badge tone="plain">{runtime(r)}</Badge>
        {r.fr ? <Badge tone="fr">FR</Badge> : null}
      </div>
    </div>
  </button>
);

/* ---------------------------------------------------------------- detail -- */

function YearBars({ r }) {
  const ys = r.y || [];
  if (ys.length < 2) return null;
  const max = Math.max(...ys.map(([, n]) => n));
  return (
    <div className="bars" aria-hidden="true">
      {ys.map(([y, n]) => (
        <div key={y} className="bar" title={`${y}: ${fmt(n)} airings`}>
          <span style={{ height: `${Math.max(6, (n / max) * 100)}%` }} />
          <em>{String(y).slice(2)}</em>
        </div>
      ))}
    </div>
  );
}

const Row = ({ label, children }) =>
  children ? (
    <div className="row">
      <span className="row-k">{label}</span>
      <span className="row-v">{children}</span>
    </div>
  ) : null;

function Detail({ r, onClose }) {
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    document.body.classList.add("locked");
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.classList.remove("locked");
    };
  }, [onClose]);

  return (
    <div className="scrim" onClick={onClose} role="presentation">
      <aside
        className="sheet"
        role="dialog"
        aria-modal="true"
        aria-label={r.title}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="sheet-grip" />
        <button className="sheet-close" onClick={onClose} aria-label="Close">
          <CloseIcon />
        </button>

        <div className="sheet-hero">
          <Thumb r={r} size="hero" />
          <div className="sheet-head">
            <h2>{r.title}</h2>
            {r.fr && r.fr !== r.title ? <p className="fr">{r.fr}</p> : null}
            <div className="badges">
              <Badge tone={`t-${r.type}`}>{TYPE_LABEL[r.type]}</Badge>
              <Badge tone="plain">{years(r)}</Badge>
              {r.fr ? <Badge tone="fr">FR title</Badge> : null}
              <Badge tone="plain">EN logs</Badge>
            </div>
          </div>
        </div>

        <div className="sheet-facts">
          <div className="fact">
            <b>{fmt(r.airings)}</b>
            <span>airings</span>
          </div>
          <div className="fact">
            <b>{r.episodes ? fmt(r.episodes) : "—"}</b>
            <span>episodes logged</span>
          </div>
          <div className="fact">
            <b>{r.median ? `${Math.round(r.median)}′` : "—"}</b>
            <span>typical slot</span>
          </div>
        </div>

        <YearBars r={r} />
        <p className="cap">Airings per year in the CRTC log</p>

        <div className="rows">
          <Row label="First logged">{r.first || "—"}</Row>
          <Row label="Last logged">{r.last || "—"}</Row>
          <Row label="Active">{years(r)}</Row>
          {r.alias && r.alias.length ? <Row label="Also logged as">{r.alias.join(" · ")}</Row> : null}
          <Row label="Country">{r.country}</Row>
          <Row label="First released">{r.year}</Row>
          <Row label="Genre">{r.genre.join(", ")}</Row>
          <Row label="What it's about">
            {(r.themes || []).map((t) => THEME_LABEL[t] || t).join(" · ")}
          </Row>
          <Row label="Tags">{r.tags.join(", ")}</Row>
        </div>

        <div className="sheet-links">
          {r.url ? (
            <a href={r.url} target="_blank" rel="noreferrer noopener">
              Wikipedia (EN) <ExternalIcon />
            </a>
          ) : null}
          {r.fr ? (
            <a
              href={`https://fr.wikipedia.org/w/index.php?search=${encodeURIComponent(r.fr)}`}
              target="_blank"
              rel="noreferrer noopener"
            >
              Wikipedia (FR) <ExternalIcon />
            </a>
          ) : null}
        </div>
      </aside>
    </div>
  );
}

/* ------------------------------------------------------------------- app -- */

export default function App() {
  const [query, setQuery] = useState("");
  const [type, setType] = useState("all");
  const [decade, setDecade] = useState("all");
  const [runtimeId, setRuntimeId] = useState("all");
  const [tag, setTag] = useState("all");
  const [theme, setTheme] = useState("all");
  const [frOnly, setFrOnly] = useState(false);
  const [artOnly, setArtOnly] = useState(false);
  const [sort, setSort] = useState("airings");
  const [limit, setLimit] = useState(PAGE);
  const [open, setOpen] = useState(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const input = useRef(null);
  const sentinel = useRef(null);

  /* The hash carries the search, the filters and the open title: a find can be
     shared, reloaded, or sent to a phone by pasting one link. */
  const hashFor = (openId) => {
    const p = new URLSearchParams();
    const q = query.trim();
    if (q) p.set("q", q);
    if (type !== "all") p.set("type", type);
    if (tag !== "all") p.set("tag", tag);
    if (theme !== "all") p.set("theme", theme);
    if (openId) p.set("t", openId);
    const s = p.toString();
    return s ? "#" + s : window.location.pathname + window.location.search;
  };

  useEffect(() => {
    const p = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    if (p.get("q")) setQuery(p.get("q"));
    if (p.get("type")) setType(p.get("type"));
    if (p.get("tag")) setTag(p.get("tag"));
    if (p.get("theme")) setTheme(p.get("theme"));
    if (p.get("filters") === "1") setFiltersOpen(true);
    const id = p.get("t");
    setOpen(id ? BY_ID.get(id) || null : null);
    const sync = () => {
      const next = new URLSearchParams(window.location.hash.replace(/^#/, "")).get("t");
      setOpen(next ? BY_ID.get(next) || null : null);
    };
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);

  const openRecord = (r) => {
    window.history.pushState(null, "", hashFor(r.id));
    setOpen(r);
  };

  const closeRecord = () => {
    window.history.pushState(null, "", hashFor(null));
    setOpen(null);
  };

  const decades = useMemo(() => {
    const set = new Set();
    DATA.forEach((r) => {
      if (!r.from || !r.to) return;
      for (let y = Math.floor(r.from / 10) * 10; y <= r.to; y += 10) set.add(y);
    });
    return [...set].sort((a, b) => b - a);
  }, []);

  const results = useMemo(() => {
    const q = deaccent(query.trim());
    const rt = RUNTIMES.find((x) => x.id === runtimeId);
    const list = DATA.filter((r) => {
      if (type !== "all" && r.type !== type) return false;
      if (tag !== "all" && !(r.tags || []).includes(tag)) return false;
      if (theme !== "all") {
        const hit = theme === "holiday" ? isHoliday(r) : (r.themes || []).includes(theme);
        if (!hit) return false;
      }
      if (frOnly && !r.fr) return false;
      if (artOnly && !r.thumb) return false;
      if (decade !== "all" && !(r.from <= Number(decade) + 9 && r.to >= Number(decade))) return false;
      if (rt && rt.test && !rt.test(r.median)) return false;
      if (q && !KEYS.get(r.id).includes(q)) return false;
      return true;
    });
    const cmp = {
      airings: (a, b) => b.airings - a.airings,
      az: (a, b) => a.title.localeCompare(b.title),
      recent: (a, b) => (b.last || "").localeCompare(a.last || "") || b.airings - a.airings,
      longest: (a, b) => b.median - a.median || b.airings - a.airings,
    }[sort];
    return list.sort(cmp);
  }, [query, type, decade, runtimeId, tag, theme, frOnly, artOnly, sort]);

  useEffect(() => setLimit(PAGE), [query, type, decade, runtimeId, tag, theme, frOnly, artOnly, sort]);

  /* Infinite scroll. The button below the grid stays as the labelled fallback
     for browsers without IntersectionObserver, but on a phone the sentinel
     simply keeps pulling pages as you approach it. */
  useEffect(() => {
    const node = sentinel.current;
    if (!node || limit >= results.length || typeof IntersectionObserver === "undefined") return undefined;
    const io = new IntersectionObserver(
      (entries) => {
        /* the observer fires once on registration, before the grid has laid
           out, when the sentinel still sits at the top of the page: without
           the scroll guard that first callback loaded two extra pages */
        if (!entries.some((e) => e.isIntersecting)) return;
        if (window.scrollY < 120) return;
        setLimit((n) => Math.min(n + PAGE, results.length));
      },
      { rootMargin: "700px 0px" }
    );
    io.observe(node);
    return () => io.disconnect();
  }, [limit, results.length]);

  useEffect(() => {
    if (!open) window.history.replaceState(null, "", hashFor(null));
  }, [query, type, tag, theme]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "/" && document.activeElement !== input.current) {
        e.preventDefault();
        input.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const activeFilters =
    (type !== "all" ? 1 : 0) +
    (decade !== "all" ? 1 : 0) +
    (runtimeId !== "all" ? 1 : 0) +
    (tag !== "all" ? 1 : 0) +
    (theme !== "all" ? 1 : 0) +
    (frOnly ? 1 : 0) +
    (artOnly ? 1 : 0);

  const reset = () => {
    setType("all");
    setDecade("all");
    setRuntimeId("all");
    setTag("all");
    setTheme("all");
    setFrOnly(false);
    setArtOnly(false);
  };

  return (
    <div className="app">
      <header className="top">
        <div className="brand">
          <a className="mark" href="#top" aria-label="Teletoon Archive home">
            <span className="dot" />
            TELETOON
          </a>
          <span className="range">CRTC logs · 1999–2015</span>
        </div>

        <label className="search">
          <SearchIcon />
          <input
            ref={input}
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search a show or a French title…"
            aria-label="Search the archive"
            autoComplete="off"
            spellCheck="false"
          />
          {query ? (
            <button type="button" className="clear" onClick={() => setQuery("")} aria-label="Clear search">
              <CloseIcon />
            </button>
          ) : (
            <kbd>/</kbd>
          )}
        </label>

        <nav className="chips" aria-label="Filter by type">
          {TYPE_ORDER.map((t) => (
            <button
              key={t}
              className={type === t ? "chip on" : "chip"}
              onClick={() => setType(t)}
              aria-pressed={type === t}
            >
              {t === "all" ? "Everything" : TYPE_LABEL[t] + (t === "series" ? "" : "s")}
            </button>
          ))}
        </nav>
      </header>

      <main id="top">
        <section className="stats">
          <div>
            <b>{fmt(DATA.length)}</b>
            <span>titles</span>
          </div>
          <div>
            <b>{fmt(TOTAL_AIRINGS)}</b>
            <span>airings</span>
          </div>
          <div>
            <b>{fmt(DATA.filter((r) => r.thumb).length)}</b>
            <span>with artwork</span>
          </div>
          <div>
            <b>{fmt(DATA.filter((r) => r.fr).length)}</b>
            <span>with French titles</span>
          </div>
        </section>

        <div className="toolbar">
          <p className="count">
            <b>{fmt(results.length)}</b> {results.length === 1 ? "match" : "matches"}
            {activeFilters ? (
              <button className="link" onClick={reset}>
                reset {activeFilters} filter{activeFilters > 1 ? "s" : ""}
              </button>
            ) : null}
          </p>
          <div className="toolbar-right">
            <button
              className={filtersOpen ? "ghost on" : "ghost"}
              onClick={() => setFiltersOpen((v) => !v)}
              aria-expanded={filtersOpen}
            >
              Filters{activeFilters ? ` · ${activeFilters}` : ""}
            </button>
            <label className="sort">
              <span>Sort</span>
              <select value={sort} onChange={(e) => setSort(e.target.value)}>
                {SORTS.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>

        <section className={filtersOpen ? "filters open" : "filters"}>
          <div className="filter-block">
            <h4>Decade</h4>
            <div className="chips wrap">
              <button className={decade === "all" ? "chip on" : "chip"} onClick={() => setDecade("all")}>
                Any
              </button>
              {decades.map((d) => (
                <button
                  key={d}
                  className={decade === String(d) ? "chip on" : "chip"}
                  onClick={() => setDecade(String(d))}
                >
                  {d}s
                </button>
              ))}
            </div>
          </div>

          <div className="filter-block">
            <h4>Typical slot length</h4>
            <div className="chips wrap">
              {RUNTIMES.map((r) => (
                <button
                  key={r.id}
                  className={runtimeId === r.id ? "chip on" : "chip"}
                  onClick={() => setRuntimeId(r.id)}
                >
                  {r.label}
                </button>
              ))}
            </div>
          </div>

          <div className="filter-block">
            <h4>When it aired</h4>
            <div className="chips wrap">
              <button className={tag === "all" ? "chip on" : "chip"} onClick={() => setTag("all")}>
                Any
              </button>
              {SLOT_TAGS.map((t) => (
                <button
                  key={t.id}
                  className={tag === t.id ? "chip on" : "chip"}
                  onClick={() => setTag(t.id)}
                  aria-pressed={tag === t.id}
                >
                  {t.label}
                </button>
              ))}
            </div>
          </div>

          <div className="filter-block">
            <h4>What it's about</h4>
            <div className="chips wrap">
              <button
                className={theme === "all" ? "chip on" : "chip"}
                onClick={() => setTheme("all")}
                aria-pressed={theme === "all"}
              >
                Any
              </button>
              {THEMES.map((t) => (
                <button
                  key={t.id}
                  className={theme === t.id ? "chip on" : "chip"}
                  onClick={() => setTheme(t.id)}
                  aria-pressed={theme === t.id}
                  title={`${t.count} titles`}
                >
                  {t.label}
                  <span className="n">{t.count}</span>
                </button>
              ))}
            </div>
            <p className="hint">
              These describe the content, not the slot. “Holiday” gathers Christmas, Halloween, Easter and
              Valentine's titles in one tap.
            </p>
          </div>

          <div className="filter-block">
            <h4>Refine</h4>
            <div className="chips wrap">
              <button className={frOnly ? "chip on" : "chip"} onClick={() => setFrOnly((v) => !v)} aria-pressed={frOnly}>
                French title known
              </button>
              <button className={artOnly ? "chip on" : "chip"} onClick={() => setArtOnly((v) => !v)} aria-pressed={artOnly}>
                Has artwork
              </button>
            </div>
            <p className="hint">
              Hunting a memory? Try a decade plus a slot length — an 11-minute cartoon sits in “6–15 min”.
            </p>
          </div>
        </section>

        {results.length === 0 ? (
          <div className="empty">
            <h3>Nothing logged under those filters.</h3>
            <p>The logs are messy: try a shorter search term, or clear a filter.</p>
            <button className="ghost" onClick={reset}>
              Clear filters
            </button>
          </div>
        ) : (
          <>
            <div className="grid">
              {results.slice(0, limit).map((r) => (
                <Card key={r.id} r={r} onOpen={openRecord} />
              ))}
            </div>
            {limit < results.length ? (
              <>
                <div ref={sentinel} className="sentinel" aria-hidden="true" />
                <button className="more" onClick={() => setLimit((n) => n + PAGE)}>
                  Show {Math.min(PAGE, results.length - limit)} more
                  <em>{fmt(results.length - limit)} left</em>
                </button>
              </>
            ) : null}
          </>
        )}

        <footer>
          <p>
            Built from the{" "}
            <a
              href="https://archive.org/details/teletoon-english-crtc-logs-1999-2015"
              target="_blank"
              rel="noreferrer noopener"
            >
              Teletoon English CRTC logs, 1999–2015
            </a>
            . Metadata and artwork via Wikipedia / Wikidata. Not affiliated with Teletoon or Corus.
          </p>
          <p className="fine">MIT licensed · {fmt(TOTAL_AIRINGS)} logged airings parsed</p>
        </footer>
      </main>

      {open ? <Detail r={open} onClose={closeRecord} /> : null}
    </div>
  );
}
