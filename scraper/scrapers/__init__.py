# -*- coding: utf-8 -*-
"""
Shared utilities and configuration for award scrapers.

This package is the single source of truth for CEREMONY_MAP and URL_TEMPLATES.
"""

import json
import os
import re
import time
from urllib.parse import unquote

import requests
from bs4 import BeautifulSoup, Tag

# TMDB v3 key (read-only, also used client-side). Override with the TMDB_API_KEY env var.
# An empty variable (e.g. a CI secret that is not set) falls back to the default key too
TMDB_API_KEY = os.environ.get('TMDB_API_KEY') or "4399b8147e098e80be332f172d1fe490"
TMDB_BASE_URL = "https://api.themoviedb.org/3"

# ============ YEAR TO CEREMONY MAPPING ============
# Season year is the SECOND year (e.g., 2024/25 season = year 2025).
# Every award follows a fixed offset from the season year, so the map is
# generated instead of hand-maintained: a new season only needs LAST_SEASON bumped
# (or nothing at all, since it follows the calendar).

FIRST_SEASON = 2001


SEASON_START_MONTH = 9  # September (Venice). Keep in sync with SEASON_START_MONTH in app.js


def current_season_year():
    """Season end year: Sep-Dec belongs to the next ceremony year (e.g. Sep 2025 -> 2026)."""
    from datetime import date
    today = date.today()
    return today.year + 1 if today.month >= SEASON_START_MONTH else today.year


# Map through the season after the current one, so upcoming ceremonies are always covered.
LAST_SEASON = current_season_year() + 1

# award -> (offset, first season year available). Value = season_year - offset.
_CEREMONY_OFFSETS = {
    'oscar': (1928, FIRST_SEASON),     # 97th Academy Awards = 2025
    'gg': (1943, FIRST_SEASON),        # 82nd Golden Globes = 2025
    'bafta': (1947, FIRST_SEASON),     # 78th BAFTA = 2025
    'sag': (1994, FIRST_SEASON),       # 31st SAG = 2025 (renamed "Actor Awards" from 32nd)
    'critics': (1995, FIRST_SEASON),   # 30th Critics' Choice = 2025
    'afi': (1, FIRST_SEASON),          # AFI Awards <film year>
    'nbr': (1, FIRST_SEASON),          # NBR Awards <film year>
    'venice': (1944, FIRST_SEASON),    # 81st Venice (Sept 2024) = season 2024/25
    'pga': (1989, FIRST_SEASON),       # 36th PGA = 2025
    'lafca': (1, FIRST_SEASON),        # <film year> LAFCA
    'wga': (1948, FIRST_SEASON),       # 77th WGA = 2025
    'adg': (1, FIRST_SEASON),          # ADG Awards <film year>
    'gotham': (1, FIRST_SEASON),       # Gotham <film year>
    'annie': (1973, FIRST_SEASON),     # 52nd Annie = 2025
    'astra': (2017, 2018),             # 8th Astra = 2025 (formerly HCA, started 2018)
    'spirit': (1985, FIRST_SEASON),    # 40th Spirit = 2025
    'bifa': (1, FIRST_SEASON),         # BIFA <film year>
    'cannes': (1, FIRST_SEASON),       # Cannes 2025 (May) = season 2025/26
    'nyfcc': (1, FIRST_SEASON),        # <film year> NYFCC
}

# DGA: 2026+ uses ordinal edition numbers (Wikipedia scraping, 78th = 2026).
# Historical years (pre-2026) use the film year (dga_awards.json fallback).
DGA_WIKIPEDIA_FROM = 2026


def _build_ceremony_map():
    ceremony_map = {}
    for award, (offset, first) in _CEREMONY_OFFSETS.items():
        ceremony_map[award] = {y: y - offset for y in range(first, LAST_SEASON + 1)}
    ceremony_map['dga'] = {
        y: (y - 1948 if y >= DGA_WIKIPEDIA_FROM else y - 1)
        for y in range(FIRST_SEASON, LAST_SEASON + 1)
    }
    return ceremony_map


CEREMONY_MAP = _build_ceremony_map()

# Wikipedia URL templates - use {ord} placeholder for ordinal (like 82nd, 31st)
URL_TEMPLATES = {
    'oscar': 'https://en.wikipedia.org/wiki/{ord}_Academy_Awards',
    'gg': 'https://en.wikipedia.org/wiki/{ord}_Golden_Globe_Awards',
    'bafta': 'https://en.wikipedia.org/wiki/{ord}_British_Academy_Film_Awards',
    # SAG Awards renamed to "Actor Awards" starting from 32nd edition (2026)
    'sag': 'https://en.wikipedia.org/wiki/{ord}_Screen_Actors_Guild_Awards',
    'sag_new': 'https://en.wikipedia.org/wiki/{ord}_Actor_Awards',  # 32nd+ editions
    'critics': 'https://en.wikipedia.org/wiki/{ord}_Critics%27_Choice_Awards',
    'nbr': 'https://en.wikipedia.org/wiki/National_Board_of_Review_Awards_{year}',
    'venice': 'https://it.wikipedia.org/wiki/{ord}%C2%AA_Mostra_internazionale_d%27arte_cinematografica_di_Venezia',
    'pga': 'https://en.wikipedia.org/wiki/{ord}_Producers_Guild_of_America_Awards',
    'dga': 'https://en.wikipedia.org/wiki/{ord}_Directors_Guild_of_America_Awards',
    'lafca': 'https://en.wikipedia.org/wiki/{year}_Los_Angeles_Film_Critics_Association_Awards',
    'wga': 'https://en.wikipedia.org/wiki/{ord}_Writers_Guild_of_America_Awards',
    'adg': 'https://en.wikipedia.org/wiki/Art_Directors_Guild_Awards_{year}',
    'gotham': 'https://en.wikipedia.org/wiki/Gotham_Independent_Film_Awards_{year}',
    'astra': 'https://en.wikipedia.org/wiki/{ord}_Astra_Film_Awards',
    'spirit': 'https://en.wikipedia.org/wiki/{ord}_Independent_Spirit_Awards',
    'bifa': 'https://en.wikipedia.org/wiki/British_Independent_Film_Awards_{year}',
    'nyfcc': 'https://en.wikipedia.org/wiki/{year}_New_York_Film_Critics_Circle_Awards'
}


def ordinal(n):
    """Convert number to ordinal (1st, 2nd, 3rd, etc.)"""
    suffix = 'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    return f"{n}{suffix}"


HTTP_HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}


# Pages that could not be read during this run although they may exist: {url: reason}.
# A page that is simply not there yet (404, or a redirect to the generic article) is not listed.
FETCH_FAILURES = {}

_RETRY_STATUS = {429, 500, 502, 503, 504}
_MAX_RETRY_WAIT = 30


def _retry_wait(response, attempt):
    """Seconds before the next attempt: Retry-After when the server sends one, else a backoff."""
    try:
        wait = int(response.headers.get('Retry-After', ''))
    except (AttributeError, TypeError, ValueError):
        wait = 2 * (attempt + 1)
    return min(max(wait, 1), _MAX_RETRY_WAIT)


def _get_page(url, retries, timeout):
    """(soup, None), (None, None) when the page does not exist, or (None, reason) when it could not be read"""
    reason = None
    for attempt in range(retries + 1):
        response = None
        try:
            response = requests.get(url, headers=HTTP_HEADERS, timeout=timeout)
            if response.status_code == 200:
                soup = BeautifulSoup(response.text, 'html.parser')
                # Every article has this element: without it this is an error page or a cut-off reply
                if soup.find(class_='mw-parser-output'):
                    return soup, None
                reason = 'not a Wikipedia article (error page?)'
            elif response.status_code in (404, 410):
                print(f"    Error: HTTP {response.status_code}")
                return None, None
            else:
                reason = f'HTTP {response.status_code}'
                if response.status_code not in _RETRY_STATUS:
                    print(f"    Error: {reason}")
                    return None, reason
        except requests.RequestException as e:
            reason = f'{type(e).__name__}'
        print(f"    Error: {reason} (attempt {attempt + 1} of {retries + 1})")
        if attempt < retries:
            time.sleep(_retry_wait(response, attempt))
    return None, reason


def fetch_page(url, retries=3, timeout=20):
    """
    Fetch and parse a Wikipedia page. Network errors, throttling (429) and server errors are
    retried; a page that does not exist is looked for under its alternative titles.
    Returns None when nothing was found; FETCH_FAILURES tells "unreachable" from "not published".
    """
    for candidate in [url, *alternative_urls(url)]:
        if candidate != url:
            print(f"    Trying {candidate}")
        soup, reason = _get_page(candidate, retries, timeout)
        if reason:
            FETCH_FAILURES[url] = reason
            return None
        if not soup:
            continue
        target = edition_redirect_target(candidate, soup)
        if target:
            print(f"    Page not published yet: redirects to '{target}'")
            continue
        FETCH_FAILURES.pop(url, None)
        return soup
    FETCH_FAILURES.pop(url, None)
    return None


# Titles Wikipedia could move a ceremony page to, tried only when the usual one does not exist.
# (pattern of the usual title, first-edition offset or None, alternative titles). The offset turns
# the film year into the edition number: LAFCA 2025 is the 51st, so 1974.
# NYFCC did exactly this in 2026 and has its own fallback in nyfcc.py.
_ALTERNATIVE_TITLES = [
    (r'(?P<year>\d{4})_Los_Angeles_Film_Critics_Association_Awards', 1974,
     ['{ord}_Los_Angeles_Film_Critics_Association_Awards']),
    (r'National_Board_of_Review_Awards_(?P<year>\d{4})', 1928,
     ['{year}_National_Board_of_Review_Awards', '{ord}_National_Board_of_Review_Awards']),
    (r'Gotham_Independent_Film_Awards_(?P<year>\d{4})', 1990,
     ['{year}_Gotham_Film_Awards', '{ord}_Gotham_Film_Awards']),
    (r'British_Independent_Film_Awards_(?P<year>\d{4})', 1997,
     ['{year}_British_Independent_Film_Awards', '{ord}_British_Independent_Film_Awards']),
    (r'Art_Directors_Guild_Awards_(?P<year>\d{4})', 1995,
     ['{year}_Art_Directors_Guild_Awards', '{ord}_Art_Directors_Guild_Awards']),
    (r'(?P<year>\d{4})_Cannes_Film_Festival', 1947, ['{ord}_Cannes_Film_Festival']),
    (r'(?P<ord>\d+\w\w)_Actor_Awards', None, ['{ord}_Screen_Actors_Guild_Awards']),
    (r'(?P<ord>\d+\w\w)_Astra_Film_Awards', None, ['{ord}_Astra_Awards']),
    (r"(?P<ord>\d+\w\w)_Critics%27_Choice_Awards", None, ['{ord}_Critics%27_Choice_Movie_Awards']),
]


def alternative_urls(url):
    """Other addresses the same edition could be published at"""
    base, _, title = url.rpartition('/wiki/')
    for pattern, offset, titles in _ALTERNATIVE_TITLES:
        m = re.fullmatch(pattern, title)
        if m:
            parts = m.groupdict()
            if offset:
                parts['ord'] = ordinal(int(parts['year']) - offset)
            return [f'{base}/wiki/{t.format(**parts)}' for t in titles]
    return []


# Edition markers in a Wikipedia title: ordinals ("54th") and years ("2026")
_EDITION_TOKEN = re.compile(r'\b(\d+(?:st|nd|rd|th)|(?:19|20)\d{2})\b')


def edition_redirect_target(url, soup):
    """
    Wikipedia serves redirects with HTTP 200, so a ceremony page that doesn't exist yet
    (e.g. "54th_Annie_Awards" -> "Annie_Award") would be parsed as the generic award page.
    Returns the redirect target title if it lost the requested edition, else None.
    Renames that keep the edition (e.g. "31st Screen Actors Guild Awards" -> "31st Actor Awards") pass.
    """
    if not soup.find(class_='mw-redirectedfrom'):
        return None
    canonical = soup.find('link', rel='canonical')
    if not canonical or not canonical.get('href'):
        return None
    requested = unquote(url.rsplit('/wiki/', 1)[-1]).replace('_', ' ')
    target = unquote(canonical['href'].rsplit('/wiki/', 1)[-1]).replace('_', ' ')
    tokens = _EDITION_TOKEN.findall(requested)
    if tokens and not all(t in _EDITION_TOKEN.findall(target) for t in tokens):
        return target
    return None


def own_text(li):
    """
    Text of a list item without its nested lists. On Wikipedia the winner's <li> often
    contains the other nominees as a nested <ul>, whose text must not leak into the winner.
    """
    parts = []
    for node in li.children:
        if getattr(node, 'name', None) in ('ul', 'ol'):
            continue
        parts.append(node.get_text(separator=' ') if hasattr(node, 'get_text') else str(node))
    return ' '.join(' '.join(parts).split())


_NAME_FILM_SPLIT = re.compile(r'\s*[–—]\s*|\s+-\s+')


def clean_person_name(name):
    """Only the person: drops the character and the notes some pages put next to the name.
    "Harry Dean Stanton as Lucky" -> "Harry Dean Stanton",
    "Chadwick Boseman (posthumously)" -> "Chadwick Boseman"."""
    name = re.sub(r'\s*\(\s*posthumous(?:ly)?\b[^)]*\)', '', name, flags=re.IGNORECASE)
    name = re.split(r'\s+as\s+', name, maxsplit=1)[0]
    return ' '.join(name.split()).strip(' ,')


def person_and_film(li):
    """
    "Name – Film as Character" read from the item's own text, not from its links:
    unlinked names ("Matt Damon – Invictus as François Pienaar") used to take the
    first link (the character), and "Joel Coen and Ethan Coen – Film" took the
    second person as the film. The film is the item's first italic title.
    Returns (name, film) or None when the item is not in that form.
    """
    text = re.sub(r'\[[^\]]*\]|[‡†*]', '', own_text(li))
    parts = _NAME_FILM_SPLIT.split(text, maxsplit=1)
    if len(parts) != 2:
        return None
    name = clean_person_name(parts[0])
    if len(name) < 2 or len(name.split()) > 9:
        return None
    film = None
    for node in li.children:
        if not isinstance(node, Tag) or node.name in ('ul', 'ol'):
            continue
        i_tag = node if node.name == 'i' else node.find('i')
        if i_tag:
            film = re.sub(r'\[[^\]]*\]|[‡†*]', '', i_tag.get_text(' ', strip=True))
            film = re.sub(r'[\s\-–—]+$', '', film)
            break
    if not film:
        film = re.split(r'\s+as\s+', parts[1], maxsplit=1)[0].strip()
    film = ' '.join(film.split())
    return (name, film) if film else None


def write_json(path, data):
    """Write a JSON file in one step: an interrupted run never leaves a half-written season file."""
    tmp = f'{path}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def init_results():
    """Initialize empty results dictionary"""
    return {
        'best-film': [],
        'best-director': [],
        'best-actor': [],
        'best-actress': []
    }


# Hardcoded gender for performers where TMDB is unreliable (1=Female, 2=Male)
KNOWN_GENDER = {
    # 2025 Gotham
    'Sopé Dìrísù': 2, 'Jessie Buckley': 1, 'Rose Byrne': 1,
    'Lee Byung-hun': 2, 'Ethan Hawke': 2, 'Jennifer Lawrence': 1,
    'Wagner Moura': 2, "Josh O'Connor": 2, 'Amanda Seyfried': 1,
    'Tessa Thompson': 1, 'Wunmi Mosaku': 1, 'Benicio del Toro': 2,
    'Jacob Elordi': 2, 'Inga Ibsdotter Lilleaas': 1, 'Indya Moore': 1,
    'Adam Sandler': 2, 'Andrew Scott': 2, 'Alexander Skarsgård': 2,
    'Stellan Skarsgård': 2, 'Teyana Taylor': 1,
    # 2025 Spirit — Lead Performance
    'Naomi Ackie': 1, 'Everett Blunck': 2, 'Chang Chen': 2,
    'Joel Edgerton': 2, 'Dylan O\'Brien': 2, 'Théodore Pellerin': 2,
    'Ben Whishaw': 2,
    # 2025 Spirit — Supporting Performance
    'Zoey Deutch': 1, 'Kirsten Dunst': 1, 'Rebecca Hall': 1,
    'Nina Hoss': 1, 'Archie Madekwe': 2, 'Kali Reis': 1,
    'Jacob Tremblay': 2, 'Haipeng Xu': 1,
    # 2025 Spirit — Best Lead (gendered fallback)
    'Kathleen Chalfant': 1, 'Keke Palmer': 1, 'Jane Levy': 1,
    # 2026 Gotham — Lead / Supporting Performance
    'Mahershala Ali': 2, 'Gillian Anderson': 1, 'Jeon Do-yeon': 1, 'John Early': 2,
    'John Malkovich': 2, 'Ian McKellen': 2, 'Julianne Moore': 1, 'Sophie Okonedo': 1,
    'John Turturro': 2, 'Tom Courtenay': 2, 'Esmé Creed-Miles': 1, 'Penélope Cruz': 1,
    'Adam Driver': 2, 'Andrew Garfield': 2, 'Skyler Gisondo': 2, 'Sandra Hüller': 1,
    "Kate O'Flynn": 1, 'Tao Okamoto': 1, 'Channing Tatum': 2,
    # 2026 BIFA — Lead / Supporting Performance
    'Juliette Binoche': 1, 'Erin Doherty': 1, 'Leisa Gwenllian': 1, 'Jonathan Jules': 2,
    'Tut Nyuot': 2, 'Anna Calder-Marshall': 1, 'Sekou Diaby': 2, 'Claire Foy': 1,
    'Billie Piper': 1, 'Bill Pullman': 2,
    # 2027 Spirit — Lead / Supporting Performance (Moon Choi has no gender on TMDB)
    'Moon Choi': 1, 'Inde Navarrette': 1, 'Rosalind Eleazar': 1, 'Adriana Paz': 1,
    'Hiam Abbass': 1, 'Danielle Brooks': 1, 'Willem Dafoe': 2, 'Will Poulter': 2,
    'Reed Birney': 2, 'John Cho': 2,
}

# Performers whose gender could not be determined during this run (they end up in best-actor).
# The pipeline blocks the upload of a season while this is not empty: a TMDB outage must not
# silently move actresses into the actor category.
UNKNOWN_GENDER = set()

_GENDER_ATTEMPTS = 4


def _same_person(a, b):
    """Same name, or one full name inside the other as whole words ("Lee Byung-hun" / "Lee Byung-hun Jr.").
    Bare substrings are not enough: "Chang Chen" is not "Chang Cheng"."""
    a, b = a.lower().split(), b.lower().split()
    short, long = sorted((a, b), key=len)
    if a == b:
        return True
    return len(short) >= 2 and any(long[i:i + len(short)] == short for i in range(len(long) - len(short) + 1))


def get_person_gender(name):
    """Get gender of a person. Checks hardcoded map first, then TMDB API.
    Returns: 1 = Female, 2 = Male, 0 = Unknown (recorded in UNKNOWN_GENDER)"""
    # Check hardcoded map first
    for known_name, gender in KNOWN_GENDER.items():
        if _same_person(known_name, name):
            return gender

    # Fallback to TMDB, retrying with backoff (TMDB often resets connections under load)
    for attempt in range(_GENDER_ATTEMPTS):
        try:
            url = f"{TMDB_BASE_URL}/search/person"
            params = {'api_key': TMDB_API_KEY, 'query': name}
            response = requests.get(url, params=params, timeout=10)
            if response.status_code == 200:
                results = response.json().get('results', [])
                if not results:
                    break  # TMDB answered: nobody by that name, retrying won't help
                gender = results[0].get('gender', 0)
                if gender in (1, 2):
                    return gender
                break  # person found but gender not set on TMDB
            print(f"    TMDB lookup for '{name}' returned HTTP {response.status_code} (attempt {attempt+1})")
        except Exception as e:
            print(f"    TMDB lookup failed for '{name}' (attempt {attempt+1}): {e}")
        if attempt < _GENDER_ATTEMPTS - 1:
            time.sleep(2 ** attempt)

    UNKNOWN_GENDER.add(name)
    print(f"    ⚠ Unknown gender for '{name}' — placed in best-actor; add it to KNOWN_GENDER")
    return 0

