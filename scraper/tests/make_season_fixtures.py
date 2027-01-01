# -*- coding: utf-8 -*-
"""
Records, for every award, the Wikipedia pages its scraper reads in one season, so that
test_season_pages.py can replay the whole season offline and compare it with the checked data.

Run by hand when a season is complete and its data has been checked:
    py scraper/tests/make_season_fixtures.py 2026
"""

import gzip
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bs4 import BeautifulSoup, Comment  # noqa: E402

import master_scraper  # noqa: E402,F401  (loads every scraper module)
import scrapers  # noqa: E402

FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'season')
_KEEP_ATTRS = {'id', 'class', 'title', 'href', 'colspan', 'rowspan', 'style', 'hreflang', 'lang'}


def scraper_modules():
    return [m for name, m in list(sys.modules.items())
            if name == 'master_scraper' or name.startswith('scrapers')]


def trim(soup):
    """The article without what no parser reads (scripts, references, navigation boxes)."""
    soup = BeautifulSoup(str(soup), 'html.parser')
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for tag in soup.select('script, style, link, meta, .navbox, .reflist, .mw-editsection, figure, img, noscript'):
        tag.decompose()
    for tag in soup.find_all(True):
        tag.attrs = {k: v for k, v in tag.attrs.items() if k in _KEEP_ATTRS}
    return str(soup)


def patched(fetch, gender):
    """Replace the network functions in every scraper module; returns a function that undoes it."""
    saved = []
    for m in scraper_modules():
        for name, new in (('fetch_page', fetch), ('get_person_gender', gender)):
            if hasattr(m, name):
                saved.append((m, name, getattr(m, name)))
                setattr(m, name, new)
    return lambda: [setattr(*s) for s in saved]


def main(season):
    os.makedirs(FIXTURES_DIR, exist_ok=True)
    real_fetch, real_gender = scrapers.fetch_page, scrapers.get_person_gender
    for award in master_scraper.ALL_AWARDS:
        pages, genders = {}, {}

        def fetch(url, *args, **kwargs):
            soup = real_fetch(url, *args, **kwargs)
            pages[url] = trim(soup) if soup else None
            return soup

        def gender(name):
            genders[name] = real_gender(name)
            return genders[name]

        undo = patched(fetch, gender)
        try:
            result = master_scraper.scrape_single_award(award, season)
        finally:
            undo()
        n = sum(len(v) for v in result.values())
        path = os.path.join(FIXTURES_DIR, f'{award}_{season}.json.gz')
        with gzip.GzipFile(path, 'wb', mtime=0) as f:
            f.write(json.dumps({'pages': pages, 'genders': genders}, ensure_ascii=False).encode('utf-8'))
        print(f'FIXTURE {award} {season}: {n} results, {len(pages)} page(s), {os.path.getsize(path) // 1024} KB')


if __name__ == '__main__':
    main(int(sys.argv[1]))
