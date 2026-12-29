# -*- coding: utf-8 -*-
"""Late awards, partial losses, impossible winner counts, and a stable merge order."""

import copy
import glob
import json
import os
from datetime import date

import pytest
from bs4 import BeautifulSoup

import master_scraper
import scrape_and_upload
import scrapers
from conftest import DATA_DIR
from data_quality import find_issues, find_missing_awards
from scrapers import CEREMONY_MAP
from scrapers.astra import scrape_astra_logic
from season_checks import AWARD_DUE, overdue_awards


def rows(award, n, winners=1):
    return [{'name': f'Film {i}', 'awards': {award: 'Y' if i < winners else 'X'}} for i in range(n)]


def test_every_award_has_a_due_date():
    assert set(AWARD_DUE) == set(CEREMONY_MAP)


def test_missing_award_is_late_only_after_its_date():
    assert 'nyfcc' not in overdue_awards({}, 2027, date(2026, 12, 1))
    assert 'nyfcc' in overdue_awards({}, 2027, date(2026, 12, 29))
    assert 'nyfcc' not in overdue_awards({'best-film': rows('nyfcc', 1)}, 2027, date(2026, 12, 29))


def test_nominees_without_winner_become_late():
    data = {'best-film': rows('gg', 6, winners=0)}
    assert 'gg' not in overdue_awards(data, 2027, date(2027, 1, 5))
    assert 'no winner' in overdue_awards(data, 2027, date(2027, 2, 1))['gg']


def test_partial_loss_is_reported():
    before = {'best-film': rows('gg', 10)}
    assert find_missing_awards(before, {'best-film': rows('gg', 9)}) == []
    assert find_missing_awards(before, {'best-film': rows('gg', 12)}) == []
    assert 'now 5' in find_missing_awards(before, {'best-film': rows('gg', 5)})[0]
    assert 'winner' in find_missing_awards(before, {'best-film': rows('gg', 10, winners=0)})[0]


def test_corrected_name_is_not_a_loss():
    before = {'best-film': rows('gg', 5)}
    after = copy.deepcopy(before)
    after['best-film'][3]['name'] = 'Film Three'
    assert find_missing_awards(before, after) == []


def test_nominees_read_as_winners_are_blocked():
    assert any('10 winners' in i for i in find_issues({'best-film': rows('oscar', 10, winners=10)}))
    assert find_issues({'best-film': rows('oscar', 10)}) == []


@pytest.mark.parametrize('path', sorted(glob.glob(os.path.join(DATA_DIR, 'data_*_*.json'))),
                         ids=lambda p: os.path.basename(p)[5:-5])
def test_saved_seasons_pass_the_winner_limits(path):
    with open(path, encoding='utf-8') as f:
        assert [i for i in find_issues(json.load(f)) if 'at most' in i] == []


@pytest.mark.parametrize('order', [('astra', 'gg'), ('gg', 'astra')])
def test_role_does_not_depend_on_which_page_answers_first(order):
    pages = {'gg': 'Supporting', 'astra': 'Leading'}
    results = {a: {'best-actor': [{'name': 'Actor', 'film': 'Film', 'role': pages[a], 'awards': {a: 'X'}}]}
               for a in order}
    merged = master_scraper.merge_results(results)
    assert [(e['role'], sorted(e['awards'])) for e in merged['best-actor']] == [('Supporting', ['astra', 'gg'])]


def test_astra_performers_have_a_role():
    html = '''<table class="wikitable"><tr>
      <td><div>Best Actor in a Motion Picture – Drama</div><ul><li>Ann One – Film A as X</li></ul></td>
      <td><div>Best Supporting Actress in a Motion Picture – Drama</div><ul><li>Bea Two – Film B as Y</li></ul></td>
    </tr></table>'''
    data = scrape_astra_logic(BeautifulSoup(html, 'html.parser'))
    assert [(e['name'], e['role']) for e in data['best-actor']] == [('Ann One', 'Leading')]
    assert [(e['name'], e['role']) for e in data['best-actress']] == [('Bea Two', 'Supporting')]


def test_unreachable_page_is_a_failure_not_an_empty_award(monkeypatch):
    events = []
    monkeypatch.setattr(scrape_and_upload, 'emit_event', lambda t, d=None: events.append((t, d)))

    def fake(award, year):
        scrapers.FETCH_FAILURES['https://en.wikipedia.org/wiki/84th_Golden_Globe_Awards'] = 'HTTP 503'
        return {}
    monkeypatch.setattr(master_scraper, 'scrape_single_award', fake)
    try:
        assert scrape_and_upload.scrape_award_with_logging('gg', 2027, scrape_and_upload.ScrapeReport(2027)) is None
    finally:
        scrapers.FETCH_FAILURES.clear()
    assert 'HTTP 503' in events[-1][1]['error']
