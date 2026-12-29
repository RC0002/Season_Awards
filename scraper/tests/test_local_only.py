# -*- coding: utf-8 -*-
"""
--local-only (the desktop app's "save locally" mode) must never touch Firebase: not the season
upload and not analysis.json. firebase_upload needs the service account just to be imported,
so the pipeline must also run with that module unavailable.
"""

import sys

import pytest


@pytest.fixture
def pipeline(monkeypatch):
    # Any import of firebase_upload now fails, as it would on CI without credentials
    monkeypatch.setitem(sys.modules, 'firebase_upload', None)
    sys.modules.pop('scrape_and_upload', None)
    import scrape_and_upload

    calls = {'analysis_upload': [], 'uploads': 0}
    monkeypatch.setattr(scrape_and_upload, 'scrape_year_enhanced', lambda year, parallel=True: {'best-film': []})
    monkeypatch.setattr(scrape_and_upload, 'load_year_data', lambda year: None)
    monkeypatch.setattr(scrape_and_upload, 'save_year_data', lambda year, data: None)
    monkeypatch.setattr(scrape_and_upload, 'fetch_all_tmdb_images', lambda: None)
    monkeypatch.setattr(scrape_and_upload, 'generate_analysis_json',
                        lambda years_to_update=None, upload=True: calls['analysis_upload'].append(upload))

    def fake_upload(years, force=False):
        calls['uploads'] += 1
        return 0, 0, []
    monkeypatch.setattr(scrape_and_upload, 'upload_with_change_detection', fake_upload)
    yield scrape_and_upload, calls
    sys.modules.pop('scrape_and_upload', None)


def test_local_only_never_uploads(pipeline):
    module, calls = pipeline
    module.run_full_pipeline(years=[2027], parallel=False, local_only=True)
    assert calls['analysis_upload'] == [False]
    assert calls['uploads'] == 0


def test_default_run_still_uploads(pipeline):
    module, calls = pipeline
    module.run_full_pipeline(years=[2027], parallel=False)
    assert calls['analysis_upload'] == [True]
    assert calls['uploads'] == 1
