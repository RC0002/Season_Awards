# CLAUDE.md — Season Awards Nomination Tracker

## Project Overview
Web app that tracks, predicts, and analyzes major film awards candidates throughout the season.
- **Scrapes** data from Wikipedia for 20+ award ceremonies (Oscar, Golden Globe, BAFTA, SAG, etc.)
- **Enriches** with TMDB metadata (posters, genres)
- **Visualizes** in a premium dark/gold themed SPA
- **Uploads** to Firebase Realtime Database for live updates

## Commands
```bash
py -m pytest                                          # all tests, offline, under a minute
py -m pytest scraper/tests/test_venice_names.py        # one file
py scraper/audit.py                                   # saved season vs sources, read-only (--all = every season, ~3 min)
py -m http.server 8765                                # site at http://localhost:8765/
build_wpf.bat                                         # rebuild ScraperWPF.exe after editing ScraperWPF.cs
```
Check UI changes in a browser at desktop and phone width, dark theme, with the console open.

## Tech Stack
- **Frontend:** Vanilla JS SPA (`app.js` ~4.1K lines), HTML, CSS (dark/gold theme). No framework.
- **Scraper:** Python 3 (`scraper/`), uses `requests` + `beautifulsoup4` for Wikipedia parsing, `tmdbv3api` for enrichment.
- **Data:** JSON files in `data/` (one per season: `data_YYYY_YYYY.json`, plus `analysis.json`).
- **Backend:** Firebase Realtime Database (public read, anonymous writes denied). Web config in `firebase-config.js` (gitignored, generated from the `FIREBASE_CONFIG` secret on deploy).
- **Desktop Launcher:** C# WPF app `ScraperWPF.cs` (rule `launcher`)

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
│   ├── data_YYYY_YYYY.json # Per-season awards data (2000-2027)
│   └── analysis.json       # Aggregated stats for control panel
├── scraper/                # Python scraping engine
│   ├── scrape_and_upload.py    # MAIN orchestrator (scrape → TMDB → upload)
│   ├── master_scraper.py       # Generic Wikipedia table parser + dispatch (scrape_single_award)
│   ├── tmdb_match.py           # Finds the right film / person on TMDB, or nothing
│   ├── audit.py                # Read-only check of saved seasons against the sources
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

### Scraping (details: rule `scraper`)
- **ONLY** scrape the current season; past seasons in `data/` are corrected only for verified errors, with a backup
- An upload is blocked when results disappear or look wrong: never work around the block, find out why

### Site (details: rule `site`)
- Vanilla JS, no build step. Escape Firebase/TMDB text with `escapeHtml()` before innerHTML
- When changing CSS/JS, bump the `?v=` query on its tag in `index.html`

### Code Style
- JavaScript: no semicolons convention not enforced, mixed styles — match surrounding code
- Python: standard PEP 8, uses `requests`, `beautifulsoup4`, `tmdbv3api`
- Commit messages: English, imperative or descriptive, prefixed with type (Fix:, Docs:, etc.)

## Every addition ends with the docs
In the same change: a test (`scraper/tests/`, with a fixture if a parser changed), the rule of its topic in `.claude/rules/`
(decision taken, trap, measurement; here only what applies everywhere), the README if users see it. Correct the existing text and
drop what is no longer true instead of appending. A fix that changes no behaviour, command or file needs none of this.

## Rules by topic
Files in `.claude/rules/` load by themselves when a file in their `paths:` is opened. Before working on a topic from elsewhere
(a new file, a shell edit) read the rule first: `scraper`, `site`, `launcher`.

## Important Warnings
- `scraper/firebase-service-account.json` is a private key: never read, print or commit it
- `firebase-config.js` is gitignored — do not re-add it to the repo
- Do NOT run `scrape_and_upload.py` casually — it makes real HTTP requests to Wikipedia/TMDB and uploads to Firebase
- The `data/` JSON files are large — avoid reading them fully unless necessary
- `app.js` is ~4.1K lines — prefer targeted search/edit over reading it whole
- `generate_analysis_json()` also uploads analysis to Firebase — don't call it just to refresh local files. `--no-upload` and `--upload-only` both call it, so they still upload `analysis.json`; only `--local-only` (or `generate_analysis_json(upload=False)`) keeps it local
