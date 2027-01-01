# -*- coding: utf-8 -*-
"""
Full check of saved seasons against the sources. Read-only: it never changes a file.

    py scraper/audit.py                 the current season
    py scraper/audit.py 2010 2011       these seasons (end years)
    py scraper/audit.py --all           every season (several minutes)

For each season it checks every field the site shows:
  1. quality rules (data_quality.find_issues) and the Oscar races (5 + 5 nominees)
  2. award pages: names, films, wins and nominations, in both directions, and acting roles
  3. films: the TMDB record is the right film (people in its credits, else title and year)
  4. people: the TMDB record is someone who worked on that film, and is in the right acting category
Exit code 1 when something needs a look. ACCEPTED lists the differences already checked by hand.
"""

import contextlib
import hashlib
import io
import os
import re
import sys
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bs4 import BeautifulSoup  # noqa: E402

import master_scraper  # noqa: E402
import scrapers  # noqa: E402
import tmdb_match  # noqa: E402
from data_quality import CATEGORIES, find_issues, norm_name, norm_title, same_title  # noqa: E402

PAGE_CACHE = os.path.join(tempfile.gettempdir(), 'season_awards_pages')
CACHE_HOURS = 24

# (season, award or 'tmdb', name): checked by hand, not an error. Keep the reason.
ACCEPTED = {
    (2001, 'critics', '*'): 'old page layout the parser does not read: checked by hand against the page',
    (2012, 'tmdb', 'Harry Potter'): 'AFI award to the whole series: the first film stands for it',
    (2021, 'tmdb', 'Hamilton'): 'TMDB dates it 2025 (cinema release), it came out in 2020',
    (2001, 'tmdb', 'Last Resort'): 'TMDB writes Paweł for Paul Pawlikowski',
    (2001, 'tmdb', 'Paul Pawlikowski'): 'TMDB writes Paweł for Paul Pawlikowski',
    (2008, 'spirit', 'Tony Leung Chiu-wai'): 'the page writes Tony Leung',
    (2008, 'spirit', 'Tony Leung'): 'the page writes Tony Leung',
    (2020, 'bifa', 'Waad Al-Kateab & Edward Watts'): 'the page writes Al-Khateab',
    (2020, 'bifa', 'Waad Al-Khateab & Edward Watts'): 'the page writes Al-Khateab',
    (2010, 'venice', 'Ksenia Rappoport'): 'the list writes Kseniya',
    (2012, 'venice', 'Deanie Yip'): 'the list writes Deanie Ip',
    (2017, 'bifa', 'Steven Brandon'): 'the page writes Steve',
    (2017, 'bifa', 'Steve Brandon'): 'the page writes Steve',
    (2018, 'spirit', 'Josh Safdie and Benny Safdie'): 'the page writes Safdie brothers',
    (2018, 'spirit', 'Safdie brothers'): 'the page writes Safdie brothers',
    (2018, 'tmdb', 'Margaret Mulubwa'): 'TMDB has no such credit in I Am Not a Witch',
    (2021, 'gotham', 'Youn Yuh-jung'): 'the page writes Yuh-jung Youn',
    (2023, 'tmdb', 'Zainab Joda'): 'actress, plays the daughter Reema; not on TMDB under this name',
    (2023, 'tmdb', 'Hala Zein'): 'actress, plays the girl Zeina; no gender on TMDB',
    (2024, 'lafca', 'Lily Gladstone'): 'same person, the page parser cannot tell the gender offline',
    (2001, 'tmdb', 'Croupier'): 'made in 1998, in the awards two years later',
    (2010, 'tmdb', 'George Clooney'): 'NYFCC prize for two films in one row',
    (2010, 'tmdb', 'Ksenia Rappoport'): 'two TMDB records for the actress, neither lists The Double Hour',
    (2011, 'tmdb', 'Aidan Gillen'): 'TMDB has no cast for Treacle Junior',
}
# Other spellings of one title, as the pages write them
_SAME_FILM = [{'mulholland drive', 'mulholland dr'}, {'the butler', 'lee daniels the butler'},
              {'the diving bell and the butterfly', 'le scaphandre et le papillon'},
              {'the boy in the striped pyjamas', 'the boy in the striped pajamas'}]
# The Italian page of old festivals is laid out in ways the parser does not read, and titles are
# often Italian: Venice is checked against the English lists of winners instead
_VENICE_LISTS = {'best-film': 'Golden_Lion', 'best-director': 'Silver_Lion',
                 'best-actor': 'Volpi_Cup_for_Best_Actor', 'best-actress': 'Volpi_Cup_for_Best_Actress'}
# DGA before 2026 and ADG 2000-2003 come from hand-made files, not from a page
_FROM_FILES = {('dga', y) for y in range(2001, 2026)} | {('adg', y) for y in range(2001, 2005)}


# Golden Globe pages of these seasons have a layout where the parser calls everybody Leading:
# the roles come from golden_globe_roles()
_GG_ROLES_UNREAD = range(2001, 2019)


def accepted(season, source, name):
    return (season, source, name) in ACCEPTED or (season, source, '*') in ACCEPTED


def cached_fetch(real_fetch):
    os.makedirs(PAGE_CACHE, exist_ok=True)

    def fetch(url, *args, **kwargs):
        path = os.path.join(PAGE_CACHE, hashlib.md5(url.encode()).hexdigest() + '.html')
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < CACHE_HOURS * 3600:
            with open(path, encoding='utf-8') as f:
                return BeautifulSoup(f.read(), 'html.parser')
        soup = real_fetch(url, *args, **kwargs)
        if soup:
            # Written aside and renamed: several processes share the folder
            with open(f'{path}.{os.getpid()}', 'w', encoding='utf-8') as f:
                f.write(str(soup))
            try:
                os.replace(f'{path}.{os.getpid()}', path)
            except OSError:   # Windows: another process is reading the same page it just saved
                os.remove(f'{path}.{os.getpid()}')
        return soup
    return fetch


def _patch(data):
    """Genders taken from the saved rows (no TMDB lookups)."""
    def gender(name):
        for cat, g in (('best-actor', 2), ('best-actress', 1)):
            if any(norm_name(e['name']) == norm_name(name) for e in data.get(cat) or []):
                return g
        return 0
    for name, module in list(sys.modules.items()):
        if name == 'master_scraper' or name.startswith('scrapers'):
            if hasattr(module, 'get_person_gender'):
                module.get_person_gender = gender


def same_film(a, b):
    return same_title(a, b) or any(any(norm_title(a).startswith(t) for t in group) and
                                   any(norm_title(b).startswith(t) for t in group) for group in _SAME_FILM)


def list_rows(title, year):
    """Rows of a Wikipedia list of winners and nominees for one film year, normalized."""
    soup = FETCH('https://en.wikipedia.org/wiki/' + title)
    current, rows = None, []
    for tr in soup.select('table.wikitable tr') if soup else []:
        text = tr.get_text(' ', strip=True)
        m = re.match(r'\D{0,3}((?:19|20)\d\d)\b', text)
        current = int(m.group(1)) if m else current
        if current == year:
            rows.append(norm_title(re.sub(r'\[[^\]]*\]', '', text)))
    return rows


def golden_globe_roles(season, data):
    """Leading / Supporting of the Golden Globe nominees, from the lists of the six acting prizes."""
    roles = []
    for cat, who in (('best-actor', 'Actor'), ('best-actress', 'Actress')):
        pages = {'Supporting': [f'Golden_Globe_Award_for_Best_Supporting_{who}_–_Motion_Picture'],
                 'Leading': [f'Golden_Globe_Award_for_Best_{who}_in_a_Motion_Picture_–_{g}' for g in ('Drama', 'Musical_or_Comedy')]}
        rows = {role: [r for t in titles for r in list_rows(t, season - 1)] for role, titles in pages.items()}
        for e in data[cat]:
            if 'gg' in e['awards']:
                roles += [(cat, norm_name(e['name']), e['film'], role) for role in rows
                          if any(norm_title(e['name']) in r and norm_title(e['film']) in r for r in rows[role])]
    return roles


def check_venice(season, data):
    problems = []
    for cat, title in _VENICE_LISTS.items():
        rows = list_rows(title, season - 1)
        if not rows:
            problems.append(f'venice {cat}: list of winners not read, not checked')
            continue
        for e in data.get(cat) or []:
            if 'venice' in e['awards'] and not accepted(season, 'venice', e['name']):
                names = [norm_title(n) for n in re.split(r' and | & ', e['name'])]
                if not any(all(n in row for n in names) for row in rows):
                    problems.append(f'venice {cat}: {e["name"]} is not in the list of winners')
    return problems


def on_page_anyway(name, film, outcome, soup):
    """The parser does not know an old layout: read the line with this name and film by itself."""
    for li in soup.find_all(['li', 'tr']) if soup else []:
        own = norm_title(scrapers.own_text(li)) if li.name == 'li' else norm_title(li.get_text(' '))
        if len(own) < 400 and norm_title(name) in own and norm_title(film) in own:
            return bool(li.find(['b', 'strong']) or li.find_parent(['b', 'strong'])) == (outcome == 'Y')
    return False


def check_award(season, award, data):
    """(problems, roles): roles = [(category, person, film, role)] read on the page."""
    if award == 'venice':
        return check_venice(season, data), []
    last = {}

    def fetch(url, *args, **kwargs):
        last['soup'] = FETCH(url, *args, **kwargs)
        return last['soup']
    for name, module in list(sys.modules.items()):
        if (name == 'master_scraper' or name.startswith('scrapers')) and hasattr(module, 'fetch_page'):
            module.fetch_page = fetch
    with contextlib.redirect_stdout(io.StringIO()):
        page = master_scraper.scrape_single_award(award, season) or {}
        if page:
            page = master_scraper.merge_results({award: page})   # cleans titles as a real run does
    problems, roles = [], []
    saved_any = any(award in e['awards'] for c in CATEGORIES for e in data.get(c) or [])
    if not any(page.values()):
        if saved_any and not accepted(season, award, '*'):
            problems.append(f'{award}: page not read, {award} not checked')
        return problems, roles
    for cat in CATEGORIES:
        film_cat = cat == 'best-film'
        ours = [(e['name'], e.get('film') or '', e['awards'][award]) for e in data.get(cat) or [] if award in e['awards']]
        theirs = []
        for e in page.get(cat) or []:
            v = e['awards'].get(award)
            if v:
                theirs.append((e['name'], e.get('film') or '', v if v in ('Y', 'X') else 'Y'))
            if e.get('role') and not (award == 'gg' and season in _GG_ROLES_UNREAD):
                roles.append((cat, norm_name(e['name']), e.get('film') or '', e['role']))
        left = list(theirs)
        for name, film, outcome in ours:
            hit = next((t for t in left if (same_film(t[0], name) if film_cat else
                        norm_name(t[0]) == norm_name(name) and (not t[1] or not film or same_film(t[1], film)))), None)
            if hit:
                left.remove(hit)
                if hit[2] != outcome and not accepted(season, award, name):
                    problems.append(f'{award} {cat}: {name} is {outcome} here, {hit[2]} on the page')
            elif not accepted(season, award, name) and not on_page_anyway(name, film, outcome, last.get('soup')):
                problems.append(f'{award} {cat}: {name} ({film}) is not on the page')
        problems += [f'{award} {cat}: {t[0]} ({t[1]}, {t[2]}) is on the page, not here'
                     for t in left if not accepted(season, award, t[0])]
    return problems, roles


def check_tmdb(season, data):
    people = defaultdict(list)
    for cat in CATEGORIES[1:]:
        for e in data.get(cat) or []:
            people[norm_title(e.get('film') or '')].append(e['name'])

    def film(e):
        if e.get('tmdbType') == 'tv' or accepted(season, 'tmdb', e['name']):
            return None
        names = people[norm_title(e['name'])]
        if (e.get('note') or '').startswith('Director: '):
            names = names + [e['note'][10:]]
        if not e.get('tmdbId') or not e.get('posterPath'):
            return f'film {e["name"]}: no TMDB id or poster'
        movie = tmdb_match.film_record(e['tmdbId'])
        if movie is None:
            return f'film {e["name"]}: TMDB did not answer, not checked'
        if not tmdb_match.is_right_film(movie, e['name'], season, names):
            return f'film {e["name"]}: id {e["tmdbId"]} is {movie.get("title")} ({movie.get("release_date")})'
        if e['posterPath'] not in tmdb_match.film_pictures(movie):
            return f'film {e["name"]}: the poster is not one of this film'
        return None

    def unchecked_gender(cat, e):
        return cat != 'best-director' and master_scraper.only_gender_neutral(e, season)

    def person(job):
        cat, e = job
        if len(tmdb_match.split_people(e['name'])) > 1 or accepted(season, 'tmdb', e['name']):
            return None
        if not e.get('tmdbId'):
            return f'{cat} {e["name"]}: no TMDB record, check the category by hand' if unchecked_gender(cat, e) else None
        record = tmdb_match.person_record(e['tmdbId'])
        if record is None:
            return f'{cat} {e["name"]}: TMDB did not answer, not checked'
        # Not from the saved category: that is what has to be checked
        gender = record.get('gender')
        if cat != 'best-director' and gender == (1 if cat == 'best-actor' else 2):
            return f'{cat} {e["name"]}: wrong category, TMDB gender is {gender}'
        if tmdb_match.is_right_person(record, e['name'], e.get('film') or ''):
            if not gender and unchecked_gender(cat, e):
                return f'{cat} {e["name"]}: gender not on TMDB, check the category by hand'
            return None
        # Titles can differ (original / English): look for the person in the film's own credits
        row = next((f for f in data['best-film'] if same_title(f['name'], e.get('film') or '')), None)
        movie = tmdb_match.film_record(row['tmdbId']) if row and row.get('tmdbId') else \
            tmdb_match.find_film(e['film'], season, people[norm_title(e['film'])]) if e.get('film') else None
        credits = (movie or {}).get('credits') or {}
        if any(p['id'] == e['tmdbId'] for part in ('cast', 'crew') for p in credits.get(part) or []):
            return None
        return f'{cat} {e["name"]}: id {e["tmdbId"]} ({record.get("name")}) is not in the credits of {e.get("film")}'

    with ThreadPoolExecutor(6) as pool:
        found = list(pool.map(film, data['best-film']))
        found += pool.map(person, [(c, e) for c in CATEGORIES[1:] for e in data.get(c) or []])
    return [f for f in found if f]


def audit(season):
    data = master_scraper.load_year_data(season)
    _patch(data)
    problems = [f'rules: {i}' for i in find_issues(data)]
    roles = []
    for award in master_scraper.ALL_AWARDS:
        if (award, season) in _FROM_FILES or not any(award in e['awards'] for c in CATEGORIES for e in data.get(c) or []):
            continue
        found, read = check_award(season, award, data)
        problems += found
        roles += read
    if season in _GG_ROLES_UNREAD:
        roles += golden_globe_roles(season, data)
    for cat in ('best-actor', 'best-actress'):
        races = Counter(e.get('role') for e in data[cat] if 'oscar' in e['awards'])
        if races and races != {'Leading': 5, 'Supporting': 5}:
            problems.append(f'{cat}: Oscar nominees by role {dict(races)}')
        for e in data[cat]:
            read = {r for c, n, film, r in roles if c == cat and n == norm_name(e['name'])
                    and (not film or same_film(film, e.get('film') or ''))}
            if read and e.get('role') not in read:
                problems.append(f'{cat} {e["name"]}: role {e.get("role")} here, {"/".join(read)} on the pages')
    return season, sum(len(data[c]) for c in CATEGORIES), problems + check_tmdb(season, data)


FETCH = cached_fetch(scrapers.fetch_page)


def main(args):
    sys.stdout.reconfigure(encoding='utf-8')
    if '--all' in args:
        seasons = list(range(scrapers.FIRST_SEASON, scrapers.current_season_year() + 1))
    else:
        seasons = [int(a) for a in args] or [scrapers.current_season_year()]
    bad = rows = 0
    with ProcessPoolExecutor(min(5, len(seasons))) as pool:
        for season, n, problems in pool.map(audit, seasons):
            rows += n
            bad += len(problems)
            print(f'{season - 1}/{season}: {n} rows, ' + (f'{len(problems)} to check' if problems else 'all right'), flush=True)
            for p in problems:
                print(f'   - {p}', flush=True)
    print(f'\n{len(seasons)} season(s), {rows} rows, {bad} to check')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
