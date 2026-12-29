# -*- coding: utf-8 -*-
"""Control panel statuses (analysis.json): shared Cannes awards are fine, wrong counts are not."""

import json
import os

import pytest

import scrape_and_upload
from conftest import DATA_DIR

SHARED = ['best-director', 'best-actor', 'best-actress']   # the ties of Cannes 2026


def cannes_analysis(tmp_path, monkeypatch, season, counts):
    """Run generate_analysis_json on a made-up season with `counts` Cannes winners per category."""
    (tmp_path / 'data').mkdir()
    rows = {cat: [{'name': f'Winner {i}', 'awards': {'cannes': 'Y'}} for i in range(n)]
            for cat, n in counts.items()}
    (tmp_path / 'data' / f'data_{season}.json').write_text(json.dumps(rows), encoding='utf-8')
    monkeypatch.setattr(scrape_and_upload, '__file__', str(tmp_path / 'scraper' / 'scrape_and_upload.py'))
    (tmp_path / 'scraper').mkdir()
    scrape_and_upload.generate_analysis_json(upload=False)
    analysis = json.loads((tmp_path / 'data' / 'analysis.json').read_text(encoding='utf-8'))
    return analysis['years'][season]['cannes']


def test_cannes_2026_ties_in_real_data_are_ok(tmp_path, monkeypatch):
    with open(os.path.join(DATA_DIR, 'data_2026_2027.json'), encoding='utf-8') as f:
        season = json.load(f)
    counts = {cat: sum(e['awards'].get('cannes') == 'Y' for e in season[cat]) for cat in ['best-film'] + SHARED}
    assert counts == {'best-film': 1, 'best-director': 2, 'best-actor': 2, 'best-actress': 2}
    cannes = cannes_analysis(tmp_path, monkeypatch, '2026_2027', counts)
    assert {cat: cannes[cat]['status'] for cat in counts} == dict.fromkeys(counts, 'ok')


@pytest.mark.parametrize('category', SHARED)
@pytest.mark.parametrize('found, status', [(0, 'pending'), (1, 'error'), (3, 'error')])
def test_cannes_2026_wrong_count_is_still_reported(tmp_path, monkeypatch, category, found, status):
    cannes = cannes_analysis(tmp_path, monkeypatch, '2026_2027', {category: found})
    assert cannes[category]['status'] == status


@pytest.mark.parametrize('category', SHARED)
def test_two_winners_without_a_known_tie_are_an_error(tmp_path, monkeypatch, category):
    # 2025/26 and 2027/28 have no shared award: the 2026 exception must not leak into other years
    for i, season in enumerate(['2025_2026', '2027_2028']):
        base = tmp_path / str(i)
        base.mkdir()
        assert cannes_analysis(base, monkeypatch, season, {category: 2})[category]['status'] == 'error'
