# -*- coding: utf-8 -*-
"""
AFI parser on the 2026 page markup: the Special Award heading sits in a <section> (not a
<div>), its films may have no Wikipedia article (no link), and the next year's <section> must
stop the parser. Markup trimmed from the live page (December 2026).
"""

from bs4 import BeautifulSoup

from scrapers import afi

PAGE = """
<div class="mw-heading mw-heading2"><h2 id="2026">2026</h2></div>
<p>The 2026 AFI Awards were announced on December 3, 2026.</p>
<div class="multicol-float"><section><div class="mw-heading mw-heading3"><h3 id="Top_10_Films_25">Top 10 Films</h3></div>
<ul><li><i><a href="/wiki/Disclosure_Day">Disclosure Day</a></i></li><li><i><a href="/wiki/The_Odyssey">The Odyssey</a></i></li></ul></section></div>
<div class="multicol-float"><section><div class="mw-heading mw-heading3"><h3 id="Top_10_Television_Programs_25">Top 10 Television Programs</h3></div>
<ul><li><i><a href="/wiki/The_Pitt">The Pitt</a></i></li></ul></section></div>
<section><div class="mw-heading mw-heading3"><h3 id="AFI_Special_Award_9">AFI Special Award</h3></div>
<ul><li><i>La Bola Negra</i></li><li><i><a href="/wiki/You_Can_See_Everything">You Can See Everything</a></i></li></ul></section>
<section><div class="mw-heading mw-heading2"><h2 id="2025">2025</h2></div>
<div class="mw-heading mw-heading3"><h3 id="Top_10_Films_24">Top 10 Films</h3></div>
<ul><li><i><a href="/wiki/Hamnet">Hamnet</a></i></li></ul></section>
"""


def test_special_award_in_section_and_unlinked_films(monkeypatch):
    monkeypatch.setattr(afi, '_afi_soup_cache', BeautifulSoup(PAGE, 'html.parser'))
    films = afi.scrape_afi(2026)['best-film']
    names = [(f['name'], f.get('note')) for f in films]
    assert names == [
        ('Disclosure Day', None),
        ('The Odyssey', None),
        ('La Bola Negra', 'AFI Special Award'),          # no link: read from the text
        ('You Can See Everything', 'AFI Special Award'),
    ]
    # Television programs and the next year's films are never picked up
    assert 'The Pitt' not in [f['name'] for f in films]
    assert 'Hamnet' not in [f['name'] for f in films]
