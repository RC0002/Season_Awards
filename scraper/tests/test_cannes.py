# -*- coding: utf-8 -*-
"""
Cannes parser on the 2026 page markup: "Official Awards" and "In Competition" each sit in their
own <section>, so the h3 is no longer a sibling of the h2's wrapper. A directing duo stays one
row; co-winning actors get one row each. Markup trimmed from the live page (December 2026).
"""

from bs4 import BeautifulSoup

from scrapers import cannes

PAGE = """
<section><div class="mw-heading mw-heading2"><h2 id="Official_Selection">Official Selection</h2></div>
<section><div class="mw-heading mw-heading3"><h3 id="In_Competition">In Competition</h3></div>
<p>The following films were selected for the main competition:</p></section></section>
<section><div class="mw-heading mw-heading2"><h2 id="Official_Awards">Official Awards</h2></div>
<figure><figcaption>Cristian Mungiu, Palme d'Or winner</figcaption></figure>
<section><div class="mw-heading mw-heading3"><h3 id="In_Competition_2">In Competition</h3></div>
<ul><li><a href="/wiki/Palme_d%27Or">Palme d'Or</a>: <i><a href="/wiki/Fjord_(film)">Fjord</a></i> by <a href="/wiki/Cristian_Mungiu">Cristian Mungiu</a></li>
<li><a href="/wiki/Grand_Prix">Grand Prix</a>: <i><a href="/wiki/Minotaur">Minotaur</a></i> by <a href="/wiki/Andrey_Zvyagintsev">Andrey Zvyagintsev</a></li>
<li><a href="/wiki/Best_Director">Best Director</a>:
<ul><li><a href="/wiki/Javier_Calvo_(actor)">Javier Calvo</a> and <a href="/wiki/Javier_Ambrossi">Javier Ambrossi</a> for <i><a href="/wiki/La_bola_negra">La bola negra</a></i></li>
<li><a href="/wiki/Pawe%C5%82_Pawlikowski">Paweł Pawlikowski</a> for <i><a href="/wiki/Fatherland">Fatherland</a></i></li></ul></li>
<li><a href="/wiki/Best_Actress">Best Actress</a>: <a href="/wiki/Virginie_Efira">Virginie Efira</a> and <a href="/wiki/Tao_Okamoto">Tao Okamoto</a> for <i><a href="/wiki/All_of_a_Sudden">All of a Sudden</a></i></li>
<li><a href="/wiki/Best_Actor">Best Actor</a>: <a href="/wiki/Emmanuel_Macchia">Emmanuel Macchia</a> and <a href="/wiki/Valentin_Campagne">Valentin Campagne</a> for <i><a href="/wiki/Coward">Coward</a></i><sup>[52]</sup></li>
</ul></section>
<section><div class="mw-heading mw-heading3"><h3 id="Un_Certain_Regard_3">Un Certain Regard</h3></div>
<ul><li><a href="/wiki/Prix_Un_Certain_Regard">Un Certain Regard Award</a>: <i><a href="/wiki/Other">Other Film</a></i> by <a href="/wiki/Someone">Someone</a></li>
<li>Best Director: <a href="/wiki/Someone_Else">Someone Else</a> for <i>Another Film</i></li></ul></section></section>
"""


def test_awards_in_nested_sections(monkeypatch):
    monkeypatch.setattr(cannes, 'fetch_page', lambda url: BeautifulSoup(PAGE, 'html.parser'))
    r = cannes.scrape_cannes(2026)
    rows = lambda cat: [(e['name'], e.get('film')) for e in r[cat]]
    assert rows('best-film') == [('Fjord', None)]
    assert rows('best-director') == [('Javier Calvo and Javier Ambrossi', 'La bola negra'),   # one duo row
                                     ('Paweł Pawlikowski', 'Fatherland')]
    assert rows('best-actress') == [('Virginie Efira', 'All of a Sudden'), ('Tao Okamoto', 'All of a Sudden')]
    assert rows('best-actor') == [('Emmanuel Macchia', 'Coward'), ('Valentin Campagne', 'Coward')]
    # Un Certain Regard's own "Best Director" is not the competition's
    assert 'Someone Else' not in [e['name'] for e in r['best-director']]
    assert all(e['awards'] == {'cannes': 'Y'} for cat in r for e in r[cat])


def test_four_co_winners_in_one_line(monkeypatch):
    # Cannes 2024: the four actresses of Emilia Pérez shared Best Actress
    html = PAGE.replace(
        '<a href="/wiki/Virginie_Efira">Virginie Efira</a> and <a href="/wiki/Tao_Okamoto">Tao Okamoto</a> for <i><a href="/wiki/All_of_a_Sudden">All of a Sudden</a></i>',
        '<a href="/wiki/A">Adriana Paz</a>, <a href="/wiki/K">Karla Sofía Gascón</a>, <a href="/wiki/S">Selena Gomez</a> and <a href="/wiki/Z">Zoe Saldaña</a> for <i><a href="/wiki/E">Emilia Pérez</a></i>')
    monkeypatch.setattr(cannes, 'fetch_page', lambda url: BeautifulSoup(html, 'html.parser'))
    names = [e['name'] for e in cannes.scrape_cannes(2024)['best-actress']]
    assert names == ['Adriana Paz', 'Karla Sofía Gascón', 'Selena Gomez', 'Zoe Saldaña']
