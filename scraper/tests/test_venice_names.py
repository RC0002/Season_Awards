# -*- coding: utf-8 -*-
"""
Venice is scraped from Italian Wikipedia, which transliterates names ("Il'ja Chržanovskij"
for Ilya Khrzhanovsky) and uses Italian titles ("Il segreto di Vera Drake"). Winners and
their films take the title of the English article, read from the Italian article's
language links, but never through a redirect (on it.wiki "Benny Safdie" redirects to the
article on both Safdie brothers) and, for people, never to a title with a different word
count. A capitalisation-only difference keeps the festival spelling ("DAU" / "Dau").
Any failure keeps the Italian text.
"""

from bs4 import BeautifulSoup

from scrapers import venice

PAGE = """
<ul>
  <li>Leone d'oro al miglior film: <i><b><a title="Il segreto di Vera Drake">Il segreto di Vera Drake</a></b></i> di Mike Leigh</li>
  <li>Premio per la migliore regia: <a title="Il'ja Chržanovskij">Il'ja Chržanovskij</a> per <i><a title="DAU (film)">DAU</a></i></li>
  <li>Premio per la migliore regia: <a title="Benny Safdie">Benny Safdie</a> per <i>The Smashing Machine</i></li>
  <li>Coppa Volpi: <a title="Toni Servillo">Toni Servillo</a> per <i>La grazia</i></li>
</ul>
"""

# Italian article -> (canonical title, English article) as the article pages report them
ARTICLES = {
    'Il segreto di Vera Drake': ('Il_segreto_di_Vera_Drake', 'Vera_Drake'),
    "Il'ja Chržanovskij": ("Il%27ja_Chr%C5%BEanovskij", 'Ilya_Khrzhanovsky'),
    'DAU (film)': ('DAU_(film)', 'Dau_(film)'),
    'Benny Safdie': ('Josh_e_Benny_Safdie', 'Safdie_brothers'),      # redirect
    'Toni Servillo': ('Toni_Servillo', 'Toni_Servillo'),
}


class FakePage:
    status_code = 200

    def __init__(self, canonical, english):
        self.text = (f'<html><head><link rel="canonical" href="https://it.wikipedia.org/wiki/{canonical}"></head>'
                     f'<body><a class="interlanguage-link-target" hreflang="en" '
                     f'href="https://en.wikipedia.org/wiki/{english}">English</a></body></html>')


def fake_get(url, **kwargs):
    from urllib.parse import unquote
    title = unquote(url.rsplit('/wiki/', 1)[-1]).replace('_', ' ')
    return FakePage(*ARTICLES[title])


def _results():
    return {
        'best-film': [{'name': 'Il segreto di Vera Drake', 'awards': {'venice': 'Y'}}],
        'best-director': [
            {'name': "Il'ja Chržanovskij", 'film': 'DAU', 'awards': {'venice': 'Y'}},
            {'name': 'Benny Safdie', 'film': 'The Smashing Machine', 'awards': {'venice': 'Y'}},
        ],
        'best-actor': [{'name': 'Toni Servillo', 'film': 'La grazia', 'awards': {'venice': 'Y'}}],
        'best-actress': [],
    }


def test_winners_and_films_take_the_english_article_title(monkeypatch):
    monkeypatch.setattr(venice.requests, 'get', fake_get)
    results = venice.use_english_names(BeautifulSoup(PAGE, 'html.parser'), _results())

    assert results['best-film'][0]['name'] == 'Vera Drake'
    assert results['best-director'][0]['name'] == 'Ilya Khrzhanovsky'
    assert results['best-director'][0]['film'] == 'DAU'            # capitalisation only: kept
    assert results['best-director'][1]['name'] == 'Benny Safdie'   # redirect: kept
    assert results['best-actor'][0]['name'] == 'Toni Servillo'
    assert results['best-actor'][0]['film'] == 'La grazia'         # not linked: kept


def test_network_failure_keeps_italian_names(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError('offline')
    monkeypatch.setattr(venice.requests, 'get', boom)
    results = venice.use_english_names(BeautifulSoup(PAGE, 'html.parser'), _results())
    assert results['best-director'][0]['name'] == "Il'ja Chržanovskij"
    assert results['best-film'][0]['name'] == 'Il segreto di Vera Drake'


def test_different_word_count_is_rejected_for_people(monkeypatch):
    monkeypatch.setattr(venice.requests, 'get',
                        lambda url, **k: FakePage('Toni_Servillo', 'Toni_Servillo_and_family'))
    results = venice.use_english_names(BeautifulSoup(PAGE, 'html.parser'), _results())
    assert results['best-actor'][0]['name'] == 'Toni Servillo'


def test_markup_gives_clean_titles_and_names():
    li = BeautifulSoup("""<li>Leone d'oro al miglior film: a <i><b><a>The Wrestler</a></b></i> di Darren Aronofsky</li>""",
                       'html.parser').li
    entry = {'name': 'a The Wrestler', 'awards': {'venice': 'Y'}}
    venice.fix_from_markup(li, entry, 'best-film')
    assert entry['name'] == 'The Wrestler'

    li = BeautifulSoup("""<li>Premio speciale per la regia: a <b><a>Álex de la Iglesia</a></b> per
        <i><a>Ballata dell'odio e dell'amore</a></i> (<i>Balada triste de trompeta</i>)</li>""", 'html.parser').li
    entry = {'name': 'a Álex de la Iglesia', 'film': "Ballata dell'odio e dell'amore ( Balada triste de trompeta )",
             'awards': {'venice': 'Y'}}
    venice.fix_from_markup(li, entry, 'best-director')
    assert entry == {'name': 'Álex de la Iglesia', 'film': "Ballata dell'odio e dell'amore", 'awards': {'venice': 'Y'}}
