# -*- coding: utf-8 -*-
"""
Every run rebuilds the season from scratch: a page that does not respond, or comes back empty,
must not erase the results already collected, and the check before the upload must notice an
award that disappeared.
"""

import copy
import json

import pytest

import master_scraper
import scrape_and_upload
from data_quality import find_missing_awards

YEAR = 2027
EMPTY = {'best-film': [], 'best-director': [], 'best-actor': [], 'best-actress': []}

PREVIOUS = {
    'best-film': [
        {'name': 'Film A', 'awards': {'gg': 'Y', 'nyfcc': 'Y'}, 'genre': 'Drama', 'posterPath': '/a.jpg'},
        {'name': 'Film B', 'awards': {'gg': 'X'}, 'genre': 'Comedy', 'posterPath': '/b.jpg'},
    ],
    'best-director': [{'name': 'Dir One', 'film': 'Film A', 'awards': {'gg': 'X'}, 'profilePath': '/d.jpg'}],
    'best-actor': [{'name': 'Actor One', 'film': 'Film A', 'role': 'Leading', 'awards': {'gg': 'Y'},
                    'profilePath': '/o.jpg'}],
    'best-actress': [{'name': 'Actress One', 'film': 'Film B', 'role': 'Supporting',
                      'awards': {'gg': 'X', 'nyfcc': 'Y'}, 'profilePath': '/s.jpg'}],
}


def page(award):
    """What the scraper of `award` returns when its page is fine."""
    return {cat: [{**{k: e[k] for k in ('name', 'film', 'role', 'genre') if k in e},
                   'awards': {award: e['awards'][award]}} for e in rows if award in e['awards']]
            for cat, rows in PREVIOUS.items()}


def awards_of(data):
    return {(cat, e['name'], e.get('film'), award, v)
            for cat, rows in data.items() for e in rows for award, v in e['awards'].items()}


@pytest.fixture
def season(tmp_path, monkeypatch):
    """A season already on disk, plus fake award pages: pages[award] = result or exception."""
    (tmp_path / 'data').mkdir()
    path = tmp_path / 'data' / 'data_2026_2027.json'
    path.write_text(json.dumps(PREVIOUS), encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(master_scraper.time, 'sleep', lambda s: None)
    monkeypatch.setattr(master_scraper, 'get_tmdb_image', lambda *a, **k: (None, None))

    pages = {'gg': page('gg'), 'nyfcc': page('nyfcc')}

    def fake(award, year):
        result = pages.get(award, {})
        if isinstance(result, Exception):
            raise result
        return copy.deepcopy(result)
    monkeypatch.setattr(master_scraper, 'scrape_single_award', fake)
    return path, pages


@pytest.mark.parametrize('failure', [{}, EMPTY, RuntimeError('timeout')], ids=['no page', 'empty', 'exception'])
@pytest.mark.parametrize('parallel', [False, True])
def test_failed_page_keeps_results(season, failure, parallel):
    _, pages = season
    pages['gg'] = failure
    data = scrape_and_upload.scrape_year_enhanced(YEAR, parallel=parallel)
    assert awards_of(data) == awards_of(PREVIOUS)
    assert find_missing_awards(PREVIOUS, data) == []
    # still one row per film, with its metadata
    film = next(e for e in data['best-film'] if e['name'] == 'Film A')
    assert film['genre'] == 'Drama' and film['posterPath'] == '/a.jpg'


def test_master_scraper_run_keeps_results_too(season):
    _, pages = season
    pages['gg'] = {}
    assert awards_of(master_scraper.scrape_year(YEAR)) == awards_of(PREVIOUS)


def test_failed_category_keeps_results(season):
    _, pages = season
    pages['gg']['best-actor'] = []
    assert awards_of(scrape_and_upload.scrape_year_enhanced(YEAR, parallel=False)) == awards_of(PREVIOUS)


def test_working_page_wins_over_previous_data(season):
    """Results found by the scrape replace the old ones: nothing stale is mixed in."""
    _, pages = season
    pages['gg']['best-film'] = [{'name': 'Film B', 'genre': 'Comedy', 'awards': {'gg': 'Y'}}]
    data = scrape_and_upload.scrape_year_enhanced(YEAR, parallel=False)
    assert {(e['name'], e['awards'].get('gg')) for e in data['best-film']} == {('Film A', None), ('Film B', 'Y')}


def test_gender_correction_is_not_a_loss(season):
    _, pages = season
    moved = pages['gg']['best-actor'].pop()
    pages['gg']['best-actress'].append(moved)
    data = scrape_and_upload.scrape_year_enhanced(YEAR, parallel=False)
    assert data['best-actor'] == []
    assert find_missing_awards(PREVIOUS, data) == []


def test_first_run_without_previous_data(season):
    path, pages = season
    path.unlink()
    pages['gg'] = {}
    data = scrape_and_upload.scrape_year_enhanced(YEAR, parallel=False)
    assert {a for *_, a, _ in awards_of(data)} == {'nyfcc'}


def test_check_reports_missing_award():
    data = copy.deepcopy(PREVIOUS)
    for rows in data.values():
        for e in rows:
            e['awards'].pop('gg', None)
    issues = find_missing_awards(PREVIOUS, data)
    assert len(issues) == 4 and all('gg' in i for i in issues)
    assert find_missing_awards(PREVIOUS, PREVIOUS) == []
    assert find_missing_awards(None, data) == []


def test_pipeline_blocks_upload_and_keeps_file_when_an_award_disappears(season, monkeypatch):
    path, _ = season
    uploads, events = [], []
    incomplete = {**PREVIOUS, 'best-director': []}
    monkeypatch.setattr(scrape_and_upload, 'scrape_year_enhanced', lambda year, parallel=True: incomplete)
    monkeypatch.setattr(scrape_and_upload, 'generate_analysis_json', lambda **k: None)
    monkeypatch.setattr(scrape_and_upload, 'fetch_all_tmdb_images', lambda: None)
    monkeypatch.setattr(scrape_and_upload, 'emit_event', lambda t, d=None: events.append((t, d)))
    monkeypatch.setattr(scrape_and_upload, 'upload_with_change_detection',
                        lambda years, force=False: uploads.append(years) or (0, 0, []))

    scrape_and_upload.run_full_pipeline(years=[YEAR], parallel=False)

    assert uploads == [[]]
    issues = dict(events)['quality_issues']['issues']
    assert issues == ['best-director: gg had 1 result(s) in the previous data, now none']
    assert json.loads(path.read_text(encoding='utf-8')) == PREVIOUS
