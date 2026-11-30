# -*- coding: utf-8 -*-
"""
Venice is scraped from Italian Wikipedia, which transliterates names
("Il'ja Chržanovskij" for Ilya Khrzhanovsky). Winners take the English article title
so they match the other awards and TMDB, but never through a redirect (on it.wiki
"Benny Safdie" redirects to the Safdie brothers) and never to a title with a different
word count. Any API failure keeps the Italian name.
"""

from bs4 import BeautifulSoup

from scrapers import venice

PAGE = """
<ul>
  <li>Premio per la migliore regia: <a title="Il'ja Chržanovskij">Il'ja Chržanovskij</a> per <i><a title="DAU">DAU</a></i></li>
  <li>Premio per la migliore regia: <a title="Benny Safdie">Benny Safdie</a> per <i>The Smashing Machine</i></li>
  <li>Coppa Volpi: <a title="Toni Servillo">Toni Servillo</a> per <i>La grazia</i></li>
</ul>
"""

# Fake answers of it.wikipedia.org/w/api.php (action=query, prop=langlinks, redirects=1)
API = {
    "Il'ja Chržanovskij": {'query': {'pages': [{'title': "Il'ja Chržanovskij",
                                                'langlinks': [{'lang': 'en', 'title': 'Ilya Khrzhanovsky'}]}]}},
    'Benny Safdie': {'query': {'redirects': [{'from': 'Benny Safdie', 'to': 'Fratelli Safdie'}],
                               'pages': [{'title': 'Fratelli Safdie',
                                          'langlinks': [{'lang': 'en', 'title': 'Safdie brothers'}]}]}},
    'Toni Servillo': {'query': {'pages': [{'title': 'Toni Servillo',
                                           'langlinks': [{'lang': 'en', 'title': 'Toni Servillo'}]}]}},
}


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


def _results():
    return {
        'best-film': [{'name': 'DAU', 'awards': {'venice': 'Y'}}],
        'best-director': [
            {'name': "Il'ja Chržanovskij", 'film': 'DAU', 'awards': {'venice': 'Y'}},
            {'name': 'Benny Safdie', 'film': 'The Smashing Machine', 'awards': {'venice': 'Y'}},
        ],
        'best-actor': [{'name': 'Toni Servillo', 'film': 'La grazia', 'awards': {'venice': 'Y'}}],
        'best-actress': [],
    }


def test_persons_take_the_english_article_title(monkeypatch):
    monkeypatch.setattr(venice.requests, 'get', lambda url, params, **kw: FakeResponse(API[params['titles']]))
    results = venice.use_english_names(BeautifulSoup(PAGE, 'html.parser'), _results())

    assert results['best-director'][0]['name'] == 'Ilya Khrzhanovsky'
    assert results['best-director'][0]['film'] == 'DAU'           # films untouched
    assert results['best-director'][1]['name'] == 'Benny Safdie'  # redirect: kept
    assert results['best-actor'][0]['name'] == 'Toni Servillo'
    assert results['best-film'][0]['name'] == 'DAU'


def test_network_failure_keeps_italian_names(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError('rate limited')
    monkeypatch.setattr(venice.requests, 'get', boom)
    results = venice.use_english_names(BeautifulSoup(PAGE, 'html.parser'), _results())
    assert results['best-director'][0]['name'] == "Il'ja Chržanovskij"


def test_different_word_count_is_rejected(monkeypatch):
    payload = {'query': {'pages': [{'title': 'X', 'langlinks': [{'lang': 'en', 'title': 'Safdie brothers film duo'}]}]}}
    monkeypatch.setattr(venice.requests, 'get', lambda *a, **k: FakeResponse(payload))
    results = venice.use_english_names(BeautifulSoup(PAGE, 'html.parser'), _results())
    assert results['best-actor'][0]['name'] == 'Toni Servillo'
