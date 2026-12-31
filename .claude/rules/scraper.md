---
paths:
  - "scraper/**"
  - "data/**"
---
# Scraper and data rules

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
- `clean_person_name` keeps only the person ("Harry Dean Stanton as Lucky", "Chadwick Boseman (posthumously)"); `consolidate()` applies it to every award. The DGA uses legal names ("Daniel Boyle"): variants no rule can guess go in `_SAME_PERSON` (`data_quality.py`)
- 2026-12-31: history checked against Wikipedia. All 676 Oscar, Golden Globe, BAFTA, SAG and DGA wins match the lists of winners; 7,800 names and films match their ceremony page (not covered: Venice, Cannes, AFI, Annie, PGA, WGA, ADG, Astra 2018-2019). Fixed: people split by a name variant, and BIFA / Astra names and titles cut at a hyphen ("Marianne Jean" in "Baptiste")
