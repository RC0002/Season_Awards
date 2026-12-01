# -*- coding: utf-8 -*-
"""
BIFA parser, old section format (h3 + <ul>, "Name - Film" with a spaced hyphen).
A bare hyphen belongs to the name: "Cheng Pei-pei - Lilting", "Gugu Mbatha-Raw - Belle".

Fixture bifa_2015.html: BIFA 2014 page, only the category headings and their lists.
"""

import json
import os

from bs4 import BeautifulSoup

from conftest import DATA_DIR, FIXTURES_DIR
from scrapers import bifa

CATEGORIES = ['best-film', 'best-director', 'best-actor', 'best-actress']


def _scrape(monkeypatch):
    with open(os.path.join(FIXTURES_DIR, 'bifa_2015.html'), encoding='utf-8') as f:
        html = f.read()
    monkeypatch.setattr(bifa, 'fetch_page', lambda url: BeautifulSoup(html, 'html.parser'))
    # The section format has gendered categories: gender lookup is not used, but never hit TMDB
    monkeypatch.setattr(bifa, 'get_person_gender', lambda name: 0)
    return bifa.scrape_bifa(2015)


def _rows(data):
    return {(cat, e['name'], e.get('film') if cat != 'best-film' else None, e['awards']['bifa'])
            for cat in CATEGORIES for e in data.get(cat, []) if 'bifa' in e.get('awards', {})}


def test_hyphenated_names_are_not_split(monkeypatch):
    rows = _rows(_scrape(monkeypatch))
    assert ('best-actress', 'Cheng Pei-pei', 'Lilting', 'X') in rows
    assert ('best-actress', 'Gugu Mbatha-Raw', 'Belle', 'Y') in rows


def test_matches_verified_data(monkeypatch):
    with open(os.path.join(DATA_DIR, 'data_2014_2015.json'), encoding='utf-8') as f:
        expected = _rows(json.load(f))
    assert _rows(_scrape(monkeypatch)) == expected


def test_lead_and_supporting_roles(monkeypatch):
    result = _scrape(monkeypatch)
    roles = {(e['name'], e.get('role')) for cat in ('best-actor', 'best-actress') for e in result[cat]}
    assert ('Gugu Mbatha-Raw', 'Leading') in roles      # Best Actress
    assert ('Brendan Gleeson', 'Leading') in roles      # Best Actor
    assert ('Andrew Scott', 'Supporting') in roles      # Best Supporting Actor
    assert ('Imelda Staunton', 'Supporting') in roles   # Best Supporting Actress
