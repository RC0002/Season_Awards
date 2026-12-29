# -*- coding: utf-8 -*-
"""DGA and SAG nominees are read from the text of the item, not from the order of its links."""

import pytest
from bs4 import BeautifulSoup

from scrapers import dga
from scrapers.sag import scrape_sag_old_format

DUO = ('<a>Daniel Kwan</a> and <a>Daniel Scheinert</a> – '
       '<i><a>Everything Everywhere All at Once</a></i>')
DUO_READ = ('Daniel Kwan and Daniel Scheinert', 'Everything Everywhere All at Once')
UNLINKED = 'Jane Doe – <i><a>Some Film</a></i>'
UNLINKED_ACTOR = 'Matt Damon – <i><a>Invictus</a></i> as <a>Francois Pienaar</a>'
LINKED_ACTOR = '<a>Morgan Freeman</a> – <i><a>Invictus</a></i> as <a>Nelson Mandela</a>'


def table(header, cell):
    html = (f'<table class="wikitable"><tr><th>{header}</th></tr>'
            f'<tr><td>{cell}</td></tr></table>')
    return BeautifulSoup(html, 'html.parser')


def read(entries, award):
    return [(e['name'], e.get('film'), e['awards'][award]) for e in entries]


@pytest.mark.parametrize('cell,expected', [
    (f'<ul><li>{DUO}</li></ul>', [(*DUO_READ, 'X')]),
    (f'<ul><li>{UNLINKED}</li></ul>', [('Jane Doe', 'Some Film', 'X')]),
    ('<ul><li>Jane Doe – <i>Some Film</i></li></ul>', [('Jane Doe', 'Some Film', 'X')]),
    # winner's <li> nests the other nominees
    (f'<ul><li><b>{DUO}</b><ul><li>{UNLINKED}</li></ul></li></ul>',
     [(*DUO_READ, 'Y'), ('Jane Doe', 'Some Film', 'X')]),
    # winner in bold before the list
    (f'<p><b>{DUO}</b></p><ul><li>{UNLINKED}</li></ul>',
     [('Jane Doe', 'Some Film', 'X'), (*DUO_READ, 'Y')]),
    ('<p><b>Jane Doe</b> – <i><a>Some Film</a></i></p>', [('Jane Doe', 'Some Film', 'Y')]),
    # no dash: the links are still used
    ('<ul><li><a>Sean Baker</a>, <a>Anora</a></li></ul>', [('Sean Baker', 'Anora', 'X')]),
])
def test_dga_director_and_film(cell, expected, monkeypatch):
    monkeypatch.setattr(dga, 'fetch_page', lambda url: table('Feature Film', cell))
    assert read(dga.scrape_dga_wikipedia(79)['best-director'], 'dga') == expected


@pytest.mark.parametrize('cell,expected', [
    (f'<ul><li>{UNLINKED_ACTOR}</li></ul>', [('Matt Damon', 'Invictus', 'X')]),
    (f'<p><b>{UNLINKED_ACTOR}</b></p><ul><li>{LINKED_ACTOR}</li></ul>',
     [('Matt Damon', 'Invictus', 'Y'), ('Morgan Freeman', 'Invictus', 'X')]),
    # film not linked: the character's link is not the film
    ('<p><b><a>Matt Damon</a> – <i>Invictus</i> as <a>Francois Pienaar</a></b></p>',
     [('Matt Damon', 'Invictus', 'Y')]),
    ('<ul><li><a>Matt Damon</a> / <a>Francois Pienaar</a> – <i>Invictus</i></li></ul>',
     [('Matt Damon', 'Invictus', 'X')]),
])
def test_sag_actor_and_film(cell, expected):
    header = 'Outstanding Performance by a Male Actor in a Leading Role'
    result = scrape_sag_old_format(table(header, cell), 'sag')
    assert read(result['best-actor'], 'sag') == expected
