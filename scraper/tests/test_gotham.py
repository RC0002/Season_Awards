# -*- coding: utf-8 -*-
"""
Gotham parser: winners are bolded (other nominees nested under them) after the ceremony,
while before the ceremony the page is a flat list of nominees with no winner.

Fixtures (wikitable only):
- gotham_2026.html           -> 35th Gotham Awards (2025), after the ceremony
- gotham_2027_nominees.html  -> 36th Gotham Awards (2026), frozen snapshot taken
                                BEFORE the ceremony (do not regenerate it)
"""

import json
import os

from bs4 import BeautifulSoup

from conftest import DATA_DIR, FIXTURES_DIR
from scrapers import gotham

CATEGORIES = ['best-film', 'best-director', 'best-actor', 'best-actress']

# Female performers in the 2026 nominees snapshot (gender lookup is stubbed: no network)
WOMEN_2026 = {
    'Gillian Anderson', 'Jeon Do-yeon', 'Julianne Moore', 'Sophie Okonedo',
    'Esmé Creed-Miles', 'Penélope Cruz', 'Sandra Hüller', "Kate O'Flynn", 'Tao Okamoto',
}


def _scrape(monkeypatch, fixture, year, women):
    with open(os.path.join(FIXTURES_DIR, fixture), encoding='utf-8') as f:
        html = f.read()
    monkeypatch.setattr(gotham, 'fetch_page', lambda url: BeautifulSoup(html, 'html.parser'))
    monkeypatch.setattr(gotham, 'get_person_gender', lambda name: 1 if name in women else 2)
    return gotham.scrape_gotham(year)


def _gotham_rows(entries):
    return {(e['name'], e.get('film', ''), e['awards']['gotham'])
            for e in entries if 'gotham' in e.get('awards', {})}


def test_after_ceremony_matches_verified_data(monkeypatch):
    with open(os.path.join(DATA_DIR, 'data_2025_2026.json'), encoding='utf-8') as f:
        expected = json.load(f)
    women = {e['name'] for e in expected['best-actress']}

    result = _scrape(monkeypatch, 'gotham_2026.html', 2026, women)

    for cat in CATEGORIES:
        rows = _gotham_rows(result[cat])
        if cat == 'best-film':
            rows = {(n, '', o) for n, _, o in rows}
            exp = {(e['name'], '', e['awards']['gotham']) for e in expected[cat] if 'gotham' in e['awards']}
        else:
            exp = _gotham_rows(expected[cat])
        assert rows == exp, cat


def test_before_ceremony_has_only_nominees(monkeypatch):
    result = _scrape(monkeypatch, 'gotham_2027_nominees.html', 2027, WOMEN_2026)

    outcomes = {e['awards']['gotham'] for cat in CATEGORIES for e in result[cat]}
    assert outcomes == {'X'}  # nobody has won yet

    assert len(result['best-film']) == 11
    assert len(result['best-director']) == 5
    # Lead (10) + Supporting (10), gender-neutral
    assert len(result['best-actor']) + len(result['best-actress']) == 20
    assert {e['name'] for e in result['best-actress']} == WOMEN_2026

    names = {e['name']: e.get('film') for cat in CATEGORIES[1:] for e in result[cat]}
    assert names['Ryusuke Hamaguchi'] == 'All of a Sudden'
    assert names['Mahershala Ali'] == 'Your Mother Your Mother Your Mother'
    assert names['Tom Courtenay'] == 'Queen at Sea'  # "as Character" stripped

    # Lead / Supporting comes from the Gotham category (nothing else sets it this early)
    roles = {e['name']: e.get('role') for cat in ('best-actor', 'best-actress') for e in result[cat]}
    assert roles['Mahershala Ali'] == 'Leading'
    assert roles['Julianne Moore'] == 'Leading'
    assert roles['Tom Courtenay'] == 'Supporting'
    assert roles['Penélope Cruz'] == 'Supporting'
