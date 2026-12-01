# -*- coding: utf-8 -*-
"""
GOTHAM Awards Scraper
"""

import re

from . import CEREMONY_MAP, URL_TEMPLATES, fetch_page, get_person_gender

# "Name – Film" separator: en/em dash, or a spaced hyphen (bare hyphens belong to names/titles)
_SEPARATOR = re.compile(r'\s*[–—]\s*|\s+-\s+')


def _category_of(header):
    header = header.lower()
    if 'best feature' in header:
        return 'best-film'
    if 'best director' in header:
        return 'best-director'
    if 'lead performance' in header or 'outstanding lead' in header:
        return 'lead'
    if 'supporting performance' in header or 'outstanding supporting' in header:
        return 'supporting'
    return None


def _own_content(li):
    """Direct children of an <li>, without its nested nominee list."""
    return [node for node in li.children if getattr(node, 'name', None) not in ('ul', 'ol')]


def _li_text(li):
    text = ''.join(node.get_text() if hasattr(node, 'get_text') else str(node)
                   for node in _own_content(li))
    text = re.sub(r'\[.*?\]', '', text)
    text = re.sub(r'\(\s*tie\s*\)', '', text, flags=re.IGNORECASE)  # "(TIE)" marks shared wins
    return ' '.join(text.split())


def _is_winner(li):
    """Winners are bolded. Before the ceremony nobody is, so every entry is a nominee."""
    for node in _own_content(li):
        name = getattr(node, 'name', None)
        if name in ('b', 'strong') or (name and node.find(['b', 'strong'])):
            return True
    return False


def scrape_gotham(year):
    """
    Scrape Gotham Independent Film Awards for a specific year.

    Page structure: wikitable with one cell per category (a <div> header + a <ul>).
    - After the ceremony: the winner's <li> is bolded and nests the other nominees in a <ul>.
    - Before the ceremony: a flat <ul> of nominees, nobody bolded.
    Every <li> is read; only bolded ones are winners.

    Categories: Best Feature, Best Director, Outstanding Lead / Supporting Performance.
    Performance categories are gender-neutral, so gender comes from KNOWN_GENDER / TMDB.
    """
    gotham_year = CEREMONY_MAP['gotham'][year]
    url = URL_TEMPLATES['gotham'].format(year=gotham_year)

    print(f"  GOTHAM ({gotham_year}): {url}")

    soup = fetch_page(url)
    if not soup:
        return {}

    results = {
        'best-film': [],
        'best-director': [],
        'best-actor': [],
        'best-actress': []
    }
    seen = {cat: set() for cat in results}

    tables = soup.find_all('table', class_='wikitable')
    if not tables:
        print("    No wikitable found")
        return results

    for cell in tables[0].find_all(['th', 'td']):
        div = cell.find('div')
        if not div:
            continue
        category_type = _category_of(div.get_text().strip())
        if not category_type:
            continue

        first_ul = cell.find('ul')
        if not first_ul:
            continue

        for li in first_ul.find_all('li'):
            text = _li_text(li)
            if not text:
                continue
            outcome = 'Y' if _is_winner(li) else 'X'
            parts = _SEPARATOR.split(text, maxsplit=1)
            name = parts[0].strip()
            film = parts[1].strip() if len(parts) > 1 else None
            if not name:
                continue

            if category_type == 'best-film':
                cat, entry = 'best-film', {'name': name, 'awards': {'gotham': outcome}}
            else:
                if category_type in ('lead', 'supporting'):
                    # "Name – Film as Character" (sometimes "Name as Character – Film")
                    name = re.split(r'\s+as\s+', name, maxsplit=1)[0].strip()
                    if film:
                        film = re.split(r'\s+as\s+', film, maxsplit=1)[0].strip()
                    cat = 'best-actress' if get_person_gender(name) == 1 else 'best-actor'
                else:
                    cat = 'best-director'
                entry = {'name': name, 'awards': {'gotham': outcome}}
                if film:
                    entry['film'] = film
                if category_type in ('lead', 'supporting'):
                    entry['role'] = 'Leading' if category_type == 'lead' else 'Supporting'

            if name in seen[cat]:
                continue
            seen[cat].add(name)
            results[cat].append(entry)

    total = sum(len(v) for v in results.values())
    print(f"    Gotham {gotham_year}: Found {total} entries (Films: {len(results['best-film'])}, Dir: {len(results['best-director'])}, Actor: {len(results['best-actor'])}, Actress: {len(results['best-actress'])})")

    return results
