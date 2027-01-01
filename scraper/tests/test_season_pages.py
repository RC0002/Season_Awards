# -*- coding: utf-8 -*-
"""
A whole season replayed offline: for each award, the real Wikipedia pages in today's layout
(recorded by make_season_fixtures.py) must give back exactly the checked data of that season:
same names, films, wins, nominations and Leading / Supporting roles, nothing more, nothing less.
"""

import gzip
import json
import os

import pytest

from bs4 import BeautifulSoup

import master_scraper
from conftest import DATA_DIR
from data_quality import norm_name, norm_title, same_title
from make_season_fixtures import FIXTURES_DIR, patched

SEASON = 2026
CATEGORIES = ['best-film', 'best-director', 'best-actor', 'best-actress']


@pytest.fixture(scope='module')
def saved():
    with open(os.path.join(DATA_DIR, f'data_{SEASON - 1}_{SEASON}.json'), encoding='utf-8') as f:
        return json.load(f)


@pytest.fixture(scope='module')
def replayed():
    """{award: results}, merged the way a real run merges them."""
    results = {}
    for award in master_scraper.ALL_AWARDS:
        path = os.path.join(FIXTURES_DIR, f'{award}_{SEASON}.json.gz')
        with gzip.open(path, 'rt', encoding='utf-8') as f:
            rec = json.load(f)

        def fetch(url, *args, **kwargs):
            html = rec['pages'].get(url)
            return BeautifulSoup(html, 'html.parser') if html else None
        undo = patched(fetch, lambda name: rec['genders'].get(name, 0))
        try:
            results[award] = master_scraper.scrape_single_award(award, SEASON)
        finally:
            undo()
    return results


def rows(data, award, cat):
    return sorted((norm_name(e['name']) if cat != 'best-film' else norm_title(e['name']),
                   norm_title(e.get('film') or ''), e['awards'][award])
                  for e in data.get(cat) or [] if award in e['awards'])


@pytest.fixture(scope='module')
def merged(replayed):
    return master_scraper.merge_results(json.loads(json.dumps(replayed)))


@pytest.mark.parametrize('award', master_scraper.ALL_AWARDS)
def test_award_page_gives_the_checked_results(award, merged, saved):
    for cat in CATEGORIES:
        assert rows(merged, award, cat) == rows(saved, award, cat), cat
    assert any(rows(merged, award, cat) for cat in CATEGORIES)


def test_every_role_is_right(merged, saved):
    roles = {(c, norm_name(e['name']), norm_title(e['film'])): e.get('role')
             for c in CATEGORIES[2:] for e in saved[c]}
    wrong = [(e['name'], e.get('role'), roles.get((c, norm_name(e['name']), norm_title(e['film']))))
             for c in CATEGORIES[2:] for e in merged[c]
             if e.get('role') != roles.get((c, norm_name(e['name']), norm_title(e['film'])))]
    assert wrong == []


def test_no_film_appears_under_two_titles(merged):
    names = [e['name'] for e in merged['best-film']]
    assert [(a, b) for i, a in enumerate(names) for b in names[i + 1:] if same_title(a, b)] == []
