---
paths:
  - "ScraperWPF.cs"
  - "*.bat"
---
# Desktop launcher (ScraperWPF)

- **Desktop Launcher:** C# WPF app (`ScraperWPF.cs`, opened by `Scraper App.bat`, which rebuilds it when the .cs changed). Three modes (scrape + upload, `--local-only`, `--upload-only`); it reads the scraper's `EMIT:{json}` events (`award_*`, `quality_issues`, `tmdb_*`, `upload_year`, `upload_blocked`, `upload_skipped`, `pipeline_finish` with `not_uploaded`) and ends with a banner + Windows notification saying whether the season went online. Logs go to `logs/`. C# 5 only (no `$""`, no `?.`). `ScraperWPF.exe --preview out.png <idle|running|blocked|success|local|crash>` renders a state to PNG for checking the UI.
- `FlatButton` handles `MouseLeftButtonDown`: otherwise the press bubbles to the title bar, `DragMove()` swallows the release and the click on ✕ or — is lost
