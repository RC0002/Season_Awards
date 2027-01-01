# -*- coding: utf-8 -*-
"""
Find the TMDB record of a film or a person and make sure it is the right one.

A search by title alone returns namesakes ("Parasite" 1982, "Roma" 1972, "Moana" 2026), and the
first one used to be taken. A film is accepted only when the people listed for it in the awards
appear in its credits or, if nobody is listed, when title and year both match; a person only when
the nominated film is among their credits. No picture is better than the wrong one.
"""

import time

import requests

from data_quality import norm_name, norm_title, same_title
from scrapers import TMDB_API_KEY, TMDB_BASE_URL

_ATTEMPTS = 5
_MAX_CANDIDATES = 8


def tmdb_get(path, **params):
    """JSON of a TMDB endpoint, {} when it does not exist, None when TMDB did not answer."""
    for attempt in range(_ATTEMPTS):
        try:
            r = requests.get(f'{TMDB_BASE_URL}/{path}', params={'api_key': TMDB_API_KEY, **params}, timeout=12)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return {}
        except (requests.RequestException, ValueError):
            pass
        time.sleep(0.5 * (attempt + 1))
    return None


def film_record(film_id):
    return tmdb_get(f'movie/{film_id}', append_to_response='credits,alternative_titles,images')


def person_record(person_id):
    return tmdb_get(f'person/{person_id}', append_to_response='combined_credits,images')


def split_people(name):
    """People of a row: "Joel Coen and Ethan Coen" -> both, each as a norm_name key."""
    return [p for p in norm_name(name).split(' and ') if p]


def _credit_names(movie):
    credits = movie.get('credits') or {}
    return {norm_name(p.get('name') or '') for p in credits.get('cast') or []}\
        | {norm_name(p.get('name') or '') for p in credits.get('crew') or [] if p.get('job') == 'Director'}


def _titles(movie):
    return [movie.get('title'), movie.get('original_title')]\
        + [t.get('title') for t in (movie.get('alternative_titles') or {}).get('titles') or []]


def is_right_film(movie, title, season=None, people=()):
    """
    season: season end year; its films come out the year before (festivals and late releases
            stretch that to two years before, up to the season year itself).
    people: names listed with the film in the season (directors, performers).
    """
    if not movie:
        return False
    titles = [t for t in _titles(movie) if t]
    year = int((movie.get('release_date') or '0')[:4] or 0)
    wanted = {p for name in people for p in split_people(name)}
    credited = _credit_names(movie)
    # Without a name to check, title and year are all there is: two years before at most
    # ("The Good Shepherd" 2004 was taken for the 2006 one)
    oldest = 4 if wanted and credited else 2
    if season and year and not season - oldest <= year <= season:
        return False
    if wanted and credited:
        # Word overlap too: TMDB writes "Mehmet Emin Toprak" for "Emin Toprak"
        return any(w in credited for w in wanted) or any(
            len(set(w.split()) & set(c.split())) >= 2 for w in wanted for c in credited)
    return any(norm_title(t) == norm_title(title) or same_title(t, title) for t in titles) and bool(year or not season)


def film_pictures(movie):
    return {movie.get('poster_path')} | {p['file_path'] for p in (movie.get('images') or {}).get('posters') or []}


def find_film(title, season=None, people=()):
    """TMDB record of the film, or None. `people` are the names listed with it in the season."""
    seen, candidates = set(), []
    for year in ([season - 1, season - 2, season, None] if season else [None]):
        found = tmdb_get('search/movie', query=title, **({'primary_release_year': year} if year else {})) or {}
        for r in (found.get('results') or [])[:5]:
            if r['id'] not in seen:
                seen.add(r['id'])
                candidates.append(r)
    exact = norm_title(title)
    candidates.sort(key=lambda r: (exact not in (norm_title(r.get('title')), norm_title(r.get('original_title'))),
                                   -(r.get('vote_count') or 0)))
    for r in candidates[:_MAX_CANDIDATES]:
        movie = film_record(r['id'])
        if is_right_film(movie, title, season, people):
            return movie
    return None


def is_right_person(person, name, film):
    """The nominated film is among the person's credits (as cast or crew)."""
    if not person:
        return False
    credits = person.get('combined_credits') or {}
    titles = {norm_title(t) for part in ('cast', 'crew') for c in credits.get(part) or []
              for t in (c.get('title'), c.get('original_title'), c.get('name'), c.get('original_name')) if t}
    wanted = norm_title(film)
    return bool(wanted) and (wanted in titles or any(same_title(film, t) for t in titles if len(t) > 5))


def person_pictures(person):
    return {person.get('profile_path')} | {p['file_path'] for p in (person.get('images') or {}).get('profiles') or []}


def find_person(name, film=None, movie=None, category=None):
    """
    (TMDB record, verified). First the credits of the nominated film, then the search by name.
    When nothing proves who it is, the only person with exactly that name is returned unverified.
    """
    key = norm_name(name)
    if movie:
        credits = movie.get('credits') or {}
        pool = [p for p in credits.get('crew') or [] if p.get('job') == 'Director'] if category == 'best-director'\
            else credits.get('cast') or []
        hit = next((p for p in pool if norm_name(p.get('name') or '') == key), None)
        if hit:
            return person_record(hit['id']), True

    results = (tmdb_get('search/person', query=name) or {}).get('results') or []
    for r in results[:_MAX_CANDIDATES] if film else []:
        person = person_record(r['id'])
        if is_right_person(person, name, film):
            return person, True
    same = [r for r in results if norm_name(r.get('name') or '') == key]
    return (person_record(same[0]['id']), False) if len(same) == 1 else (None, False)
