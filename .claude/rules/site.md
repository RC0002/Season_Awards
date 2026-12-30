---
paths:
  - "*.js"
  - "*.css"
  - "*.html"
---
# Site (frontend) rules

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
