# -*- coding: utf-8 -*-
"""
Data quality safety net for scraped seasons.

Parsers occasionally emit the same film with a different spelling ("Adaptation." / "Adaptation",
"BROKEBACK MOUNTAIN", "Oppenheimer (Universal Pictures)", "Dune (TIE)") or a person without
their film. merge_results() matches on exact strings, so every variant used to become a separate
row. This module normalizes titles and consolidates rows, and reports anything still suspicious
before a season is uploaded.

A person with rows for two DIFFERENT films (e.g. Kate Winslet 2008: The Reader / Revolutionary
Road) is legitimate and is never merged.
"""

import re
import unicodedata
from collections import Counter, defaultdict

from scrapers import clean_person_name

CATEGORIES = ['best-film', 'best-director', 'best-actor', 'best-actress']
PERSON_CATEGORIES = CATEGORIES[1:]
VALID_OUTCOMES = ('Y', 'X')
_EXTRA_FIELDS = ['posterPath', 'profilePath', 'tmdbId', 'tmdbType', 'genre', 'role']

# Trailing "(Distributor)" added by some award pages, e.g. "Past Lives (A24)"
_DISTRIBUTOR = re.compile(
    r'\s*\((?:[^()]*\b(?:Pictures|Films?|Studios?|Features|Entertainment|Releasing|Netflix|A24|Neon|'
    r'Searchlight|Focus|Apple|Amazon|MGM|Universal|Warner|Paramount|Sony|Lionsgate|Mubi|IFC|'
    r'Magnolia|Janus|Sideshow|Roadside|Orion|Disney|Pixar|DreamWorks|HBO|Bleecker|Annapurna)\b[^()]*)\)\s*$',
    re.IGNORECASE)


_SEQUEL_WORDS = {'ii', 'iii', 'iv', 'v', 'vi', 'part', 'chapter', 'vol', 'volume', 'episode', 'returns', 'reloaded'}


def clean_title(title):
    """Remove parser debris from a film title (keeps the real title untouched otherwise)."""
    if not title:
        return title
    t = title.split('\n')[0]                        # "Anora \n Ali Abbasi" -> "Anora"
    t = re.sub(r'\s*\[[^\]]*\]', '', t)             # footnotes "[1]", "[a]"
    t = re.sub(r'\s*\(tie\)', '', t, flags=re.I)    # "Dune (TIE)"
    t = re.sub(r'\s*\(posthumous(?:ly)?\)', '', t, flags=re.I)
    t = _DISTRIBUTOR.sub('', t)
    t = re.sub(r'^[\s\-–—|:,]+', '', t)            # leading "- " left by a split
    t = re.sub(r'[\s\-–—|:,]+$', '', t)            # trailing " —" (Annie: "Early Man —")
    return ' '.join(t.split())


def _strip_accents(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')


def norm_title(title):
    t = _strip_accents(clean_title(title) or '').lower()
    t = re.sub(r'\s&\s', ' and ', t)                 # "Extremely Loud & Incredibly Close" 
    m = re.match(r'^(.*), (the|a|an)$', t)            # "Curious Case Of Benjamin Button, The"
    if m:
        t = f'{m.group(2)} {m.group(1)}'
    t = re.sub(r'[^a-z0-9 ]', ' ', t)
    return ' '.join(t.split())


def same_title(a, b):
    """Same film: equal after normalization, or one is a word-prefix of the other
    ("Birdman" / "Birdman or (The Unexpected Virtue of Ignorance)")."""
    na, nb = norm_title(a), norm_title(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    short, long_ = sorted([na, nb], key=len)
    if len(short) < 5 or not long_.startswith(short + ' '):
        return False
    # A sequel is a different film: "Frozen" / "Frozen II", "Dune" / "Dune Part Two".
    # "X and Y" is a combined citation or a longer title: "Fantastic Mr. Fox and Up in the Air",
    # "Harry Potter" (series) / "Harry Potter and the Deathly Hallows".
    first_extra = long_[len(short):].split()[0]
    return not (first_extra.isdigit() or first_extra in _SEQUEL_WORDS or first_extra == 'and'
                or re.search(r'\s&\s', clean_title(a if len(norm_title(a)) > len(norm_title(b)) else b)))


# The same person credited in two ways (the DGA uses legal names): normalized spelling -> usual one
_SAME_PERSON = {
    'alejandro gonzalez inarritu': 'alejandro g inarritu',
    'aunjanue ellis': 'aunjanue ellis taylor',
    'chris e nolan': 'christopher nolan',
    'daniel boyle': 'danny boyle',
    'william condon': 'bill condon',
    'yuh jung youn': 'youn yuh jung',
    'zhang ziyi': 'ziyi zhang',
}


def norm_name(name):
    """Key for "same person": ignores case, accents, punctuation and the duo spelling.
    "Bong Joon-ho" = "Bong Joon Ho", "Leslie Odom, Jr." = "Leslie Odom Jr.",
    "Joel & Ethan Coen" = "Joel Coen and Ethan Coen"."""
    n = _strip_accents(name).lower()
    n = re.sub(r'\s*&\s*', ' and ', n)
    n = re.sub(r'[.,]', ' ', n)
    parts = [p.split() for p in n.split(' and ')]
    # Shared surname written once: "joel and ethan coen" -> "joel coen and ethan coen"
    if len(parts) == 2 and len(parts[0]) == 1 and len(parts[1]) >= 2:
        parts[0].append(parts[1][-1])
    # A duo is the same in either order: "Javier Calvo and Javier Ambrossi" = "Javier Ambrossi and Javier Calvo"
    n = ' and '.join(sorted(' '.join(p) for p in parts))
    n = ' '.join(n.replace('-', ' ').split())
    return _SAME_PERSON.get(n, n)


def _title_badness(title):
    return title.isupper() + ('(' in title) + ('[' in title) + ('\n' in title)


def _merge_awards(rows):
    """Merge award dicts; None if the same award has conflicting outcomes."""
    merged = {}
    for r in rows:
        for k, v in r.get('awards', {}).items():
            if k in merged and merged[k] != v:
                return None
            merged[k] = v
    return merged


def _combine(rows, **overrides):
    awards = _merge_awards(rows)
    if awards is None:
        return None
    # Keep the row with the most awards as the base (it usually has the cleanest metadata)
    base = dict(max(rows, key=lambda r: len(r.get('awards', {}))))
    base['awards'] = awards
    for r in rows:
        for k in _EXTRA_FIELDS:
            if k not in base and k in r:
                base[k] = r[k]
    base.update(overrides)
    return base


def _cluster(items, key, same):
    clusters = []
    for it in items:
        for c in clusters:
            if same(key(it), key(c[0])):
                c.append(it)
                break
        else:
            clusters.append([it])
    return clusters


def consolidate(data):
    """
    Clean titles and merge rows that describe the same film / person+film.
    Returns (data, notes) where notes describe every merge performed.
    """
    notes = []

    # 1) Best film: clean names, merge spelling variants
    films = []
    for e in data.get('best-film', []):
        e = dict(e)
        e['name'] = clean_title(e['name']) or e['name']
        films.append(e)
    merged_films = []
    for c in _cluster(films, lambda e: e['name'], same_title):
        if len(c) == 1:
            merged_films.append(c[0])
            continue
        best = min((e['name'] for e in c), key=lambda t: (_title_badness(t), -len(norm_title(t)), len(t)))
        combined = _combine(c, name=best)
        if combined is None:
            merged_films.extend(c)
            notes.append(f'best-film: NOT merged (conflicting outcomes): {[e["name"] for e in c]}')
        else:
            merged_films.append(combined)
            notes.append(f'best-film: merged {[e["name"] for e in c]} -> {best!r}')
    data['best-film'] = merged_films
    film_names = [e['name'] for e in merged_films]

    def canonical_film(title):
        for f in film_names:
            if same_title(title, f):
                return f
        return title

    # 2) People: clean film titles, align them to the Best Film spelling, merge variants
    for cat in PERSON_CATEGORIES:
        by_person = defaultdict(list)
        order = []
        for e in data.get(cat, []):
            e = dict(e)
            e['name'] = clean_person_name(e['name']) or e['name']
            if e.get('film'):
                film = clean_title(e['film'])
                if film:
                    e['film'] = canonical_film(film)
                else:
                    del e['film']  # the "film" was only debris, e.g. "[a]"
            key = norm_name(e['name'])
            if key not in by_person:
                order.append(key)
            by_person[key].append(e)

        out = []
        for key in order:
            rows = by_person[key]
            # Prefer the accented/longest spelling of the name ("Penélope" over "Penelope")
            name = max((r['name'] for r in rows), key=lambda n: (n != _strip_accents(n), len(n)))
            with_film = [r for r in rows if r.get('film')]
            without_film = [r for r in rows if not r.get('film')]

            groups = _cluster(with_film, lambda r: r['film'], same_title)
            # A row without film belongs to the person's only film, if there is exactly one
            if without_film and len(groups) == 1:
                groups[0].extend(without_film)
                without_film = []
            elif len(without_film) > 1:
                groups.append(without_film)
                without_film = []

            for g in groups:
                if len(g) == 1:
                    g[0]['name'] = name
                    out.append(g[0])
                    continue
                titles = [r['film'] for r in g if r.get('film')]
                film = min(titles, key=lambda t: (t not in film_names, _title_badness(t), -len(norm_title(t))))\
                    if titles else None
                overrides = {'name': name}
                if film:
                    overrides['film'] = film
                combined = _combine(g, **overrides)
                if combined is None:
                    out.extend(g)
                    notes.append(f'{cat}: NOT merged (conflicting outcomes): {name} {[r.get("film") for r in g]}')
                else:
                    out.append(combined)
                    notes.append(f'{cat}: merged {name} {[r.get("film") for r in g]} -> {film!r}')
            for r in without_film:
                r['name'] = name
                out.append(r)
        data[cat] = out

    return data, notes


def lost_results(previous, data):
    """
    Results in `previous` that disappeared from `data`: {(award, category): [previous rows]}.

    A category counts as lost when the award had rows there and now has none (a page that did not
    respond, or a section the parser no longer recognizes). A performer now listed for the same
    award in the other acting category was moved (gender correction), not lost.
    """
    now = defaultdict(set)   # (award, category) -> people / films listed now
    for cat in CATEGORIES:
        for e in data.get(cat) or []:
            for award in e.get('awards', {}):
                now[award, cat].add(norm_name(e['name']))

    lost = defaultdict(list)
    for cat in CATEGORIES:
        other = {'best-actor': 'best-actress', 'best-actress': 'best-actor'}.get(cat)
        for e in (previous or {}).get(cat) or []:
            for award in e.get('awards', {}):
                if not now.get((award, cat)) and norm_name(e['name']) not in now.get((award, other), ()):
                    lost[award, cat].append(e)
    return dict(lost)


def _award_groups(data):
    """
    {(award, group): (names listed, names that won)}. The two acting categories are one group:
    a gender correction moves a performer between them without losing anything.
    """
    groups = defaultdict(lambda: (set(), set()))
    for cat in CATEGORIES:
        group = 'acting' if cat in ('best-actor', 'best-actress') else cat
        for e in (data or {}).get(cat) or []:
            for award, outcome in e.get('awards', {}).items():
                listed, won = groups[award, group]
                listed.add(norm_name(e['name']))
                if outcome == 'Y':
                    won.add(norm_name(e['name']))
    return groups


def find_partial_losses(previous, data):
    """
    Awards still there but read only in part: every winner became a nominee, or more than a fifth
    of the names are gone. A name corrected on Wikipedia keeps the count, so it is not reported.
    """
    now = _award_groups(data)
    issues = []
    for (award, group), (listed, won) in sorted(_award_groups(previous).items()):
        listed_now, won_now = now.get((award, group), (set(), set()))
        if not listed_now:
            continue   # gone altogether: lost_results reports it
        if won and not won_now:
            issues.append(f'{group}: {award} had {len(won)} winner(s) in the previous data, now none')
        if len(listed_now) < len(listed) * 0.8:
            issues.append(f'{group}: {award} had {len(listed)} name(s) in the previous data, now {len(listed_now)}')
    return issues


def find_missing_awards(previous, data):
    """Awards, categories or large parts of them that were in the previous season data and are gone."""
    return [f'{cat}: {award} had {len(rows)} result(s) in the previous data, now none'
            for (award, cat), rows in sorted(lost_results(previous, data).items())]\
        + find_partial_losses(previous, data)


# Most winners each award can have in a category, ties included (acting: leading + supporting).
# Taken from every season since 2000. Awards made of winners only (AFI, NBR, Cannes, Venice,
# NYFCC, LAFCA) are left out: a longer list there is not a misread page.
_ONE_RACE = {'best-film': 2, 'best-director': 2, 'best-actor': 3, 'best-actress': 3}
MAX_WINNERS = {(award, cat): most
               for award in ('oscar', 'bafta', 'spirit', 'gotham', 'bifa', 'sag', 'dga', 'pga')
               for cat, most in _ONE_RACE.items()}
MAX_WINNERS.update({('gg', 'best-film'): 3, ('gg', 'best-director'): 2,
                    ('gg', 'best-actor'): 4, ('gg', 'best-actress'): 4,
                    ('wga', 'best-film'): 2, ('adg', 'best-film'): 4, ('annie', 'best-film'): 2,
                    ('critics', 'best-film'): 2, ('critics', 'best-director'): 2, ('critics', 'best-actor'): 4, ('critics', 'best-actress'): 4})


# The name of a prize read as a film title ("Palme d'Or: Dancer in the Dark" once gave a film "Palme d'Or")
_AWARD_AS_TITLE = re.compile(r"(honorary )?(palme d or|golden lion|leone d oro|silver lion|grand prix|golden bear|"
                             r"(best|outstanding) (film|feature|picture|motion picture|director|actor|actress)( .*)?|"
                             r"academy awards?|golden globes?( awards?)?|winners?|nominees?|runners? up)$")


def find_issues(data):
    """Problems that should block an automatic upload. Returns a list of strings (empty = OK)."""
    issues = []
    for (award, cat), most in MAX_WINNERS.items():
        n = sum(1 for e in data.get(cat) or [] if e.get('awards', {}).get(award) == 'Y')
        if n > most:
            issues.append(f'{cat}: {award} has {n} winners, at most {most} expected (nominees read as winners?)')
    for cat in CATEGORIES:
        keys = Counter()
        for e in data.get(cat, []):
            name = e.get('name') or ''
            film = e.get('film') or ''
            keys[(norm_name(name), norm_title(film))] += 1
            bad = {k: v for k, v in e.get('awards', {}).items() if v not in VALID_OUTCOMES}
            if bad:
                issues.append(f'{cat}: {name!r} has invalid award values {bad}')
            if not e.get('awards'):
                issues.append(f'{cat}: {name!r} has no awards')
            for title in (name, film):
                if _AWARD_AS_TITLE.match(norm_title(title)):
                    issues.append(f'{cat}: {title!r} is the name of an award, not a title')
            if '\n' in name + film or re.search(r'\[[^\]]*\]', name + film):
                issues.append(f'{cat}: {name!r} / {film!r} contains parser debris')
        for (name, film), n in keys.items():
            if n > 1:
                issues.append(f'{cat}: duplicate row {name!r} / {film!r} (x{n})')
        if cat in PERSON_CATEGORIES:
            by = defaultdict(set)
            for e in data.get(cat, []):
                by[norm_name(e['name'])].add(norm_title(e.get('film') or ''))
            for name, films in by.items():
                if '' in films and len(films - {''}) == 1:
                    issues.append(f'{cat}: {name!r} split in two rows (one without film)')
    actors, actresses = ({norm_name(e.get('name') or '') for e in data.get(c) or []} for c in ('best-actor', 'best-actress'))
    for name in sorted(actors & actresses):
        issues.append(f'{name!r} is both in best-actor and in best-actress')
    return issues
