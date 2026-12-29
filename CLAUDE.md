# CLAUDE.md — Season Awards Nomination Tracker

## Project Overview
Web app that tracks, predicts, and analyzes major film awards candidates throughout the season.
- **Scrapes** data from Wikipedia for 20+ award ceremonies (Oscar, Golden Globe, BAFTA, SAG, etc.)
- **Enriches** with TMDB metadata (posters, genres)
- **Visualizes** in a premium dark/gold themed SPA
- **Uploads** to Firebase Realtime Database for live updates

## Tech Stack
- **Frontend:** Vanilla JS SPA (`app.js` ~3.7K lines), HTML, CSS (dark/gold theme). No framework.
- **Scraper:** Python 3 (`scraper/`), uses `requests` + `beautifulsoup4` for Wikipedia parsing, `tmdbv3api` for enrichment.
- **Data:** JSON files in `data/` (one per season: `data_YYYY_YYYY.json`, plus `analysis.json`).
- **Backend:** Firebase Realtime Database (public read, anonymous writes denied). Web config in `firebase-config.js` (gitignored, generated from the `FIREBASE_CONFIG` secret on deploy).
- **Desktop Launcher:** C# WPF app (`ScraperWPF.cs`, opened by `Scraper App.bat`, which rebuilds it when the .cs changed). Three modes (scrape + upload, `--local-only`, `--upload-only`); it reads the scraper's `EMIT:{json}` events (`award_*`, `quality_issues`, `tmdb_*`, `upload_year`, `upload_blocked`, `upload_skipped`, `pipeline_finish` with `not_uploaded`) and ends with a banner + Windows notification saying whether the season went online. Logs go to `logs/`. C# 5 only (no `$""`, no `?.`). `ScraperWPF.exe --preview out.png <idle|running|blocked|success|local|crash>` renders a state to PNG for checking the UI. `scraper_app.py` is the old customtkinter launcher

## Project Structure
```
├── index.html              # SPA entry point (home page)
├── control.html            # Control panel for data validation
├── app.js                  # CORE: routing, UI rendering, stats, predictions
├── home.js                 # Home page logic (marquees, trending, animations)
├── control.js              # Control panel logic (validates data integrity)
├── styles.css / mobile.css # Styling (dark/gold premium theme)
├── modern.css              # Theme layer (fonts, glass cards, charts); drop its <link> to revert
├── overlay.css             # Film / person detail overlay (glass card); owns all .film-detail-* and .fd-* rules
├── manifest.webmanifest    # Home-screen app (standalone on iPhone/Android); icons icon-192/512, apple-touch-icon
├── firebase-config.js      # Firebase web config (gitignored)
├── data/                   # JSON data store
│   ├── data_YYYY_YYYY.json # Per-season awards data (2000-2026)
│   └── analysis.json       # Aggregated stats for control panel
├── scraper/                # Python scraping engine
│   ├── scrape_and_upload.py    # MAIN orchestrator (scrape → TMDB → upload)
│   ├── master_scraper.py       # Generic Wikipedia table parser + dispatch (scrape_single_award)
│   ├── firebase_upload.py      # Firebase upload handler
│   ├── manual_adg_data.py      # Fallback data for hard-to-scrape awards
│   ├── regenerate_analysis.py  # Regenerates analysis.json from local data
│   ├── scrapers/               # Per-award scraper modules; __init__.py = CEREMONY_MAP, URL_TEMPLATES, season logic
│   ├── tests/                  # pytest suite (offline, fixtures in tests/fixtures)
├── ScraperWPF.cs           # C# WPF desktop launcher (build with build_wpf.bat; .exe is gitignored)
├── .github/workflows/      # tests.yml (pytest, on pull requests), deploy.yml (GitHub Pages on push to main, only if tests.yml passes). Scraping is run by hand, never from CI
```

## Key Conventions

### Data Format
- Season files: `data_YYYY_YYYY.json` (e.g., `data_2025_2026.json`)
- Categories: Best Film, Director, Actor, Actress (+ special ones like Cast, Screenplay, Animation)
- A **Win** counts as both a win AND a nomination (2 points total in stats)

### Scraping Rules
- **ONLY** run the scraper for the **current ongoing season** — NEVER re-scrape historical years
- Season auto-detection: Sep-Dec → next ceremony year; Jan-Aug → current ceremony year. Same rule in `scrapers.current_season_year`, `SEASON_START_MONTH` in app.js/control.js, and ScraperWPF.cs — keep them in sync
- `CEREMONY_MAP` is generated from per-award offsets; never hand-edit year tables
- `scraper/data_quality.py` is the safety net: `consolidate()` (called by `merge_results`) cleans titles and merges rows split by title variants / missing film (never two different films, never conflicting outcomes); `find_issues()` runs before upload and blocks seasons with problems
- An award page that fails or comes back empty never erases results: `keep_previous_results()` puts back, per award and category, what the season file already had. To really remove an award's results, delete them from the season file by hand. `find_missing_awards()` is the check behind it: if something still disappeared, the season file is not overwritten and the upload is blocked
- `find_partial_losses()` also blocks an award read only in part (no winner left, or over a fifth of the names gone); `MAX_WINNERS` blocks nominees read as winners
- `fetch_page` retries 429/5xx/network errors, tries `alternative_urls()` when a title does not exist, and lists unreachable pages in `FETCH_FAILURES` ("did not answer" is not "not announced yet")
- `season_checks.py` (`AWARD_DUE`) warns about awards usually out by now but missing or without a winner; it never blocks
- `merge_results` merges in `ALL_AWARDS` order, not in the order pages answer: the first award listing a person decides the role
- Parsers: read list items with `own_text(li)` (winner `<li>` often nests the other nominees) and split "Name – Film" only on en/em dash or a spaced hyphen (bare hyphens are part of names/titles: "Lee Byung-hun", "Spider-Man")
- Person lines are read from text ("Name – *Film* as Character" via `scrapers.person_and_film`), not from the first/second link: unlinked names and duos ("Joel Coen and Ethan Coen") broke the link-based reading
- `data_quality.norm_name` treats "&"/"and", "Joel & Ethan Coen"/"Joel Coen and Ethan Coen", "Joon-ho"/"Joon Ho", "Jr."/", Jr." and a duo in either order ("Calvo and Ambrossi"/"Ambrossi and Calvo") as the same person, so such variants are merged instead of splitting a person's awards across rows
- Venice is the only award scraped from Italian Wikipedia: winners and films take the English article title, read from the Italian article page's language links (not the API, which throttles); redirects and different-word-count names are rejected
- `--force` re-uploads only the requested seasons (it no longer uploads the whole history)
- Each award's scraper lives only in `scraper/scrapers/<award>.py` (no duplicates in master_scraper.py)
- Run tests with `py -m pytest` (no network). Add a fixture via `scraper/tests/make_fixtures.py` when changing a parser
- Past seasons in `data/` are NEVER re-scraped. They may be corrected only for verified errors, carefully: check every change against the original (no award lost or added), review ambiguous cases with the user, keep a backup. A person on two rows for two DIFFERENT films is legitimate — never merge those
- Run with: `python scraper/scrape_and_upload.py`
- `--local-only` scrapes and saves files without touching Firebase at all (not even analysis.json); `firebase_upload` is imported lazily so it runs without the service account

### Frontend
- Pure vanilla JS — no frameworks, no build tools
- SPA routing handled in `app.js`: page and season live in the hash (`#/actress/2024-2025`, `#/predictions/2025-2026`); `syncUrl()` writes it, `applyRoute()` reads it on load and on back/forward. Page switches go through `openHomePage` / `openCategoryPage` / `openStatisticsPage` / `openPredictionsPage` / `openTimelinePage` (each hides the other pages; a new page must be added to all of them, to `ROUTE_PAGES`, `routeFromState` and `applyRoute`)
- Premium "Netflix-style" UI with poster marquees
- Season picker (`buildYearPicker`): custom panel over the hidden native `#year-select`, which stays the source of truth; after setting `select.value` in code call `syncYearPicker()`
- Timeline page (`#/timeline`, `seasonChampions`): per season the film / director / actor / actress with the most wins (every 'Y', Oscar included; ties go to the Oscar winner, then most nominations). Duo rows ("Phil Lord and Christopher Miller") show one photo per member, looked up on TMDB by `duoProfilePaths`
- Predictions (`calculateOscarPredictions`): score = Σ historical P(Oscar win | precursor win / nomination) per category, excluding the predicted season; chance ∝ score ^ sharpness, with the sharpness fitted (`fitSharpness`) on past seasons cut down to what is known today. Once the Oscar nominees are out only they get a chance. Fuller models (per-award logistic weights) were tried on 26 seasons: no more winners guessed, no better chances
- `oscarRaces()` is the one place that splits actor/actress into Leading and Supporting; older seasons whose nominees are not 5 + 5 are one pool with two winners
- The race chart (`renderRaceTimeline`) re-runs the prediction after each precursor in `PRECURSOR_CALENDAR` order (a typical calendar, not real dates); its three series colours are validated all-pairs
- The track record chart (`backtestPredictions`) re-predicts every past season the same way; acting hits are per Leading/Supporting race, or top-2 in the category when both winners carry the same role label
- Escape Firebase/TMDB text with `escapeHtml()` before interpolating into innerHTML
- When changing CSS/JS, bump the `?v=` query on its tag in `index.html` (GitHub Pages caches files for 10 min and browsers keep them longer)

### Code Style
- JavaScript: no semicolons convention not enforced, mixed styles — match surrounding code
- Python: standard PEP 8, uses `requests`, `beautifulsoup4`, `tmdbv3api`
- Commit messages: English, imperative or descriptive, prefixed with type (Fix:, Docs:, etc.)

## Important Warnings
- `firebase-config.js` is gitignored — do not re-add it to the repo
- Do NOT run `scrape_and_upload.py` casually — it makes real HTTP requests to Wikipedia/TMDB and uploads to Firebase
- The `data/` JSON files are large — avoid reading them fully unless necessary
- `app.js` is ~3.7K lines — prefer targeted search/edit over reading it whole
- `generate_analysis_json()` also uploads analysis to Firebase — don't call it just to refresh local files. `--no-upload` and `--upload-only` both call it, so they still upload `analysis.json`; only `--local-only` (or `generate_analysis_json(upload=False)`) keeps it local
- Historical Leading/Supporting `role` labels are unreliable in older seasons (often both winners marked Leading)
