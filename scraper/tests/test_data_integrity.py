# -*- coding: utf-8 -*-
"""Integrity checks on the season files in data/."""

import glob
import json
import os
from collections import Counter

import pytest

from conftest import DATA_DIR
from data_quality import find_issues, norm_name
from scrapers import clean_person_name

CATEGORIES = ['best-film', 'best-director', 'best-actor', 'best-actress']
SEASON_FILES = sorted(glob.glob(os.path.join(DATA_DIR, 'data_*_*.json')))
# Oscar winners per category (actor/actress include the supporting race)
OSCAR_WINNERS = {'best-film': 1, 'best-director': 1, 'best-actor': 2, 'best-actress': 2}


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def season_id(path):
    return os.path.basename(path)[5:-5]


@pytest.fixture(params=SEASON_FILES, ids=season_id)
def season(request):
    return load(request.param)


def test_award_values_are_win_or_nomination(season):
    bad = [(cat, e['name'], k, v)
           for cat in CATEGORIES for e in season.get(cat, [])
           for k, v in e.get('awards', {}).items() if v not in ('Y', 'X')]
    assert not bad


def test_no_duplicate_entries(season):
    keys = Counter((cat, e['name'], e.get('film', '')) for cat in CATEGORIES for e in season.get(cat, []))
    assert [k for k, n in keys.items() if n > 1] == []


def test_no_person_split_by_missing_film(season):
    """A person listed once with a film and once without is one nomination split in two."""
    split = []
    for cat in CATEGORIES[1:]:
        by_name = {}
        for e in season.get(cat, []):
            by_name.setdefault(e['name'], []).append(e)
        for name, entries in by_name.items():
            films = {e.get('film') for e in entries}
            if len(entries) > 1 and None in films and len(films - {None}) == 1:
                split.append((cat, name))
    assert split == []


def test_person_names_hold_only_the_person(season):
    """No "Name as Character" and no "(posthumously)"."""
    assert [e['name'] for cat in CATEGORIES[1:] for e in season.get(cat, [])
            if clean_person_name(e['name']) != e['name']] == []


def test_no_person_split_by_name_variant(season):
    """Two spellings of one person for the same film split that person's awards."""
    keys = Counter((cat, norm_name(e['name']), e.get('film', '')) for cat in CATEGORIES[1:] for e in season.get(cat, []))
    assert [k for k, n in keys.items() if n > 1] == []


def test_no_name_cut_at_a_hyphen(season):
    """An old parser read "Marianne Jean-Baptiste – Hard Truths" as Marianne Jean in "Baptiste": the same
    TMDB person then had two names in one category."""
    names = {}
    for cat in CATEGORIES[1:]:
        for e in season.get(cat, []):
            if e.get('tmdbId'):
                names.setdefault((cat, e['tmdbId']), set()).add(e['name'])
    assert [n for n in names.values() if len(n) > 1 and n != {'Robin Wright', 'Robin Wright Penn'}] == []


def test_one_director_row_per_film(season):
    """Co-directors share one row, so a second row for a film is the same person spelled differently."""
    films = Counter(e['film'] for e in season.get('best-director', []) if e.get('film'))
    assert [f for f, n in films.items() if n > 1] == []


def test_oscar_winner_counts(season):
    winners = {cat: sum(1 for e in season.get(cat, []) if e.get('awards', {}).get('oscar') == 'Y')
               for cat in CATEGORIES}
    if not any(winners.values()):
        pytest.skip('Oscars not held yet for this season')
    assert winners == OSCAR_WINNERS


def test_no_quality_issues(season):
    """Prizes read as titles, too many winners, debris, duplicates: what blocks an upload."""
    assert find_issues(season) == []


def test_oscar_acting_races_are_five_and_five(season):
    """Leading / Supporting labels: every Oscar race has five nominees and one winner."""
    for cat in ('best-actor', 'best-actress'):
        rows = [e for e in season.get(cat, []) if 'oscar' in e['awards']]
        if not rows:
            pytest.skip('Oscar nominations not out yet')
        assert Counter(e.get('role') for e in rows) == {'Leading': 5, 'Supporting': 5}, cat


def test_only_festival_awards_have_no_role(season):
    """Cannes and Venice give one acting prize without saying leading or supporting."""
    assert [(e['name'], e['film'], sorted(e['awards'])) for cat in ('best-actor', 'best-actress')
            for e in season.get(cat, []) if not e.get('role') and not set(e['awards']) <= {'cannes', 'venice'}] == []


def test_every_film_has_its_own_picture_and_id(season):
    """Two films with one TMDB id, or a film without one, is a wrong match ("The Return" had the
    poster of a Dallas special, three seasons a documentary on the Palme d'Or)."""
    films = season['best-film']
    assert [e['name'] for e in films if not (e.get('tmdbId') and e.get('posterPath'))] == []
    assert [i for i, n in Counter((e['tmdbId'], e.get('tmdbType')) for e in films).items() if n > 1] == []


def test_one_person_has_one_photo():
    """The same TMDB person everywhere: two names or two films never share a photo by mistake."""
    photos, ids = {}, {}
    for path in SEASON_FILES:
        for cat in CATEGORIES[1:]:
            for e in load(path).get(cat, []):
                if e.get('profilePath') and e.get('tmdbId'):
                    photos.setdefault(e['profilePath'], set()).add(e['tmdbId'])
                    ids.setdefault(norm_name(e['name']), set()).add(e['tmdbId'])
    assert {p: i for p, i in photos.items() if len(i) > 1} == {}
    assert {n: i for n, i in ids.items() if len(i) > 1} == {}
