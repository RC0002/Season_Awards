# -*- coding: utf-8 -*-
"""Page loading: what is retried, what is "not published yet", and alternative page titles."""

import pytest
import requests

import scrapers
from scrapers import CEREMONY_MAP, URL_TEMPLATES, alternative_urls, fetch_page, ordinal

WIKI = 'https://en.wikipedia.org/wiki/'
ARTICLE = '<html><body><div class="mw-parser-output"><p>ok</p></div></body></html>'


class Reply:
    def __init__(self, status=200, text=ARTICLE, headers=None):
        self.status_code, self.text, self.headers = status, text, headers or {}


@pytest.fixture
def web(monkeypatch):
    """web(replies): replies are served in order (the last one repeats). Returns (urls, waits)."""
    urls, waits = [], []
    monkeypatch.setattr(scrapers.time, 'sleep', waits.append)
    scrapers.FETCH_FAILURES.clear()

    def setup(*replies):
        def get(url, **kwargs):
            reply = replies[min(len(urls), len(replies) - 1)]
            urls.append(url)
            if isinstance(reply, Exception):
                raise reply
            return reply
        monkeypatch.setattr(scrapers.requests, 'get', get)
        return urls, waits
    yield setup
    scrapers.FETCH_FAILURES.clear()


@pytest.mark.parametrize('first', [Reply(429), Reply(503), requests.ConnectionError('reset'),
                                   Reply(200, '<html>Our servers are under maintenance</html>')])
def test_temporary_problem_is_retried(web, first):
    urls, _ = web(first, Reply())
    assert fetch_page(WIKI + 'X') is not None
    assert len(urls) == 2 and scrapers.FETCH_FAILURES == {}


def test_retry_after_is_respected_within_limits(web):
    _, waits = web(Reply(429, headers={'Retry-After': '7'}), Reply(429, headers={'Retry-After': '9999'}), Reply())
    assert fetch_page(WIKI + 'X') is not None
    assert waits == [7, 30]


def test_unreachable_page_is_recorded(web):
    urls, _ = web(Reply(503))
    assert fetch_page(WIKI + 'X', retries=2) is None
    assert len(urls) == 3
    assert scrapers.FETCH_FAILURES == {WIKI + 'X': 'HTTP 503'}


def test_missing_page_is_not_a_failure(web):
    urls, waits = web(Reply(404))
    assert fetch_page(WIKI + 'X') is None
    assert len(urls) == 1 and waits == [] and scrapers.FETCH_FAILURES == {}


def test_renamed_page_is_found(web):
    urls, _ = web(Reply(404), Reply())
    assert fetch_page(WIKI + '2025_Los_Angeles_Film_Critics_Association_Awards') is not None
    assert urls[1] == WIKI + '51st_Los_Angeles_Film_Critics_Association_Awards'


@pytest.mark.parametrize('award,edition', [
    ('lafca', '51st'), ('nbr', '97th'), ('gotham', '35th'), ('bifa', '28th'), ('adg', '30th')])
def test_edition_numbers_of_season_2026(award, edition):
    url = URL_TEMPLATES[award].format(year=CEREMONY_MAP[award][2026])
    assert any(f'/{edition}_' in u for u in alternative_urls(url))


def test_every_alternative_keeps_the_edition():
    for award, template in URL_TEMPLATES.items():
        ceremony = CEREMONY_MAP[award.replace('sag_new', 'sag')][2026]
        url = template.format(year=ceremony, ord=ordinal(ceremony))
        assert url not in alternative_urls(url)
    assert alternative_urls(WIKI + '9th_Astra_Film_Awards') == [WIKI + '9th_Astra_Awards']


@pytest.mark.parametrize('a,b,same', [
    ('Lee Byung-hun', 'lee byung-hun', True),
    ('Lee Byung-hun', 'Lee Byung-hun Jr.', True),
    ('Chang Chen', 'Chang Cheng', False),
    ('Ali', 'Mahershala Ali', False),
])
def test_known_gender_matches_whole_names(a, b, same):
    assert scrapers._same_person(a, b) is same


def test_write_json_leaves_the_old_file_on_error(tmp_path):
    path = tmp_path / 'season.json'
    scrapers.write_json(path, {'a': 1})
    with pytest.raises(TypeError):
        scrapers.write_json(path, {'a': object()})
    assert '"a": 1' in path.read_text(encoding='utf-8')
