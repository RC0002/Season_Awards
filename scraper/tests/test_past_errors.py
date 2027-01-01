# -*- coding: utf-8 -*-
"""One test for each kind of error once found in the saved seasons, so none comes back."""

import pytest
from bs4 import BeautifulSoup

import master_scraper
import tmdb_match
from data_quality import clean_title, find_issues
from scrapers import bifa, cannes, lafca, wga


def page(html):
    return lambda url, *a, **k: BeautifulSoup(f'<html><body>{html}</body></html>', 'html.parser')


def outcome(rows, award):
    return {e['name']: e['awards'][award] for e in rows}


# --- Parsers ---------------------------------------------------------------------------------

def test_cannes_film_is_not_the_name_of_the_prize(monkeypatch):
    """2000, 2001, 2008: the film was saved as "Palme d'Or"."""
    monkeypatch.setattr(cannes, 'fetch_page', page(
        '<div><h2>Official awards</h2></div><div><h3>In Competition</h3></div><ul>'
        '<li><i><a href="/wiki/Palme_d%27Or">Palme d\'Or</a></i>: <i><a href="#">Dancer in the Dark</a></i>'
        ' by <a href="#">Lars von Trier</a></li></ul>'))
    films = cannes.scrape_cannes(2000)['best-film']
    assert [(e['name'], e['note']) for e in films] == [('Dancer in the Dark', 'Director: Lars von Trier')]


@pytest.mark.parametrize('winner', ['<b><i>The Hurt Locker</i></b>', '<i><b>The Hurt Locker</b></i> †'])
def test_wga_winner_in_bold_either_way_round(monkeypatch, winner):
    """2010: the winners were saved as nominees."""
    monkeypatch.setattr(wga, 'fetch_page', page(
        f'<h2>Film</h2><h4>Best Original Screenplay</h4><ul><li><i>Avatar</i></li><li>{winner}</li></ul>'))
    assert outcome(wga.scrape_wga(62)['best-film'], 'wga') == {'Avatar': 'X', 'The Hurt Locker': 'Y'}


@pytest.mark.parametrize('title', ['The Boy in the Striped Pyjamas', 'Looking for Eric', 'Made in Dagenham',
                                   'Song for Marion', "Film Stars Don't Die in Liverpool", 'Couple in a Hole'])
def test_bifa_title_with_in_or_for_is_whole(title):
    """These were saved as "The Boy", "Looking", "Made", "Song", "Couple"..."""
    soup = BeautifulSoup(
        f'<h3>Best British Independent Film</h3><ul><li><b>{title}</b></li></ul>'
        f'<h3>Best Director</h3><ul><li><b>Some Person</b> – {title}</li></ul>'
        f'<h3>Best Actress</h3><ul><li><b>Other Person for {title}</b></li></ul>', 'html.parser')
    data = bifa.scrape_bifa_section_format(soup)
    assert [e['name'] for e in data['best-film']] == [title]
    assert [(e['name'], e['film']) for e in data['best-director']] == [('Some Person', title)]
    assert [(e['name'], e['film']) for e in data['best-actress']] == [('Other Person', title)]


@pytest.mark.parametrize('line', ['<b>Some Person</b> – <i>Aftersun</i>', '<b><i>Aftersun</i></b> – <b>Some Person</b>'])
def test_bifa_director_and_film_in_either_order(monkeypatch, line):
    """2021 and 2022 write the film first: film and director were swapped."""
    monkeypatch.setattr(bifa, 'fetch_page', page(
        '<table class="wikitable"><tr><th>Best Director</th></tr>'
        f'<tr><td><ul><li>{line}</li></ul></td></tr></table>'))
    assert [(e['name'], e['film']) for e in bifa.scrape_bifa_logic('')['best-director']] == [('Some Person', 'Aftersun')]


@pytest.mark.parametrize('prize', ['Best Film Not in the English Language', 'Best Foreign Language Film'])
def test_lafca_foreign_film_prize_is_not_best_film(monkeypatch, prize):
    monkeypatch.setattr(lafca, 'fetch_page', page(
        '<h2 id="Winners">Winners</h2><ul>'
        '<li>Best Film:<ul><li><i><b><a href="#">Anora</a></b></i></li></ul></li>'
        f'<li>{prize}:<ul><li><i><b><a href="#">Another Film</a></b></i></li></ul></li></ul>'))
    assert outcome(lafca.scrape_lafca(2024)['best-film'], 'lafca') == {'Anora': 'Y'}


def test_posthumous_is_not_part_of_a_title():
    assert clean_title('A Prairie Home Companion (posthumous)') == 'A Prairie Home Companion'


# --- Checks before an upload -----------------------------------------------------------------

@pytest.mark.parametrize('title', ["Palme d'Or", 'Golden Lion', 'Best Picture', 'Nominees'])
def test_a_prize_as_title_blocks_the_upload(title):
    assert any('name of an award' in i for i in find_issues({'best-film': [{'name': title, 'awards': {'cannes': 'Y'}}]}))


def test_top_ten_read_as_winners_blocks_the_upload():
    """Critics' Choice 2000: the whole top list was saved as winner."""
    films = [{'name': f'Film {i}', 'awards': {'critics': 'Y'}} for i in range(11)]
    assert any('critics has 11 winners' in i for i in find_issues({'best-film': films}))


# --- TMDB: the right film, the right person ----------------------------------------------------

def movie(id_, title, date, directors=(), cast=(), votes=10, poster='/p.jpg'):
    return {'id': id_, 'title': title, 'original_title': title, 'release_date': date, 'vote_count': votes,
            'poster_path': poster, 'images': {'posters': []}, 'alternative_titles': {'titles': []},
            'credits': {'crew': [{'id': 100 + i, 'name': n, 'job': 'Director'} for i, n in enumerate(directors)],
                        'cast': [{'id': 200 + i, 'name': n} for i, n in enumerate(cast)]}}


def person(id_, name, films, photo='/f.jpg'):
    return {'id': id_, 'name': name, 'profile_path': photo, 'images': {'profiles': []},
            'combined_credits': {'cast': [{'title': f} for f in films], 'crew': []}}


@pytest.fixture
def tmdb(monkeypatch):
    """A fake TMDB: fill `movies` and `people`; searches return them in that order."""
    db = {'movies': [], 'people': []}

    def get(path, **params):
        kind, key = path.rsplit('/', 1)
        if kind == 'search':
            if key == 'person':
                return {'results': db['people']}
            year = params.get('primary_release_year')
            return {'results': [m for m in db['movies'] if not year or m['release_date'].startswith(str(year))]}
        pool = db['movies'] if kind == 'movie' else db['people']
        return next((x for x in pool if str(x['id']) == key), {})
    monkeypatch.setattr(tmdb_match, 'tmdb_get', get)
    return db


def test_namesake_films_are_told_apart(tmdb):
    """Parasite 2019 opened the card of a 1982 horror; Roma 2018 that of Fellini's film."""
    tmdb['movies'] = [movie(1, 'Parasite', '1982-03-12', ['Charles Band'], votes=9999),
                      movie(2, 'Parasite', '2019-05-30', ['Bong Joon Ho'])]
    assert tmdb_match.find_film('Parasite', 2020, ['Bong Joon-ho'])['id'] == 2
    assert tmdb_match.find_film('Parasite', 2020)['id'] == 2
    tmdb['movies'].pop()
    assert tmdb_match.find_film('Parasite', 2020) is None


def test_same_title_same_year_is_decided_by_the_people(tmdb):
    tmdb['movies'] = [movie(1, 'Brooklyn', '2015-01-01', ['Somebody Else'], votes=9999),
                      movie(2, 'Brooklyn', '2015-11-04', ['John Crowley'], ['Saoirse Ronan'])]
    assert tmdb_match.find_film('Brooklyn', 2016, ['Saoirse Ronan'])['id'] == 2


def test_similar_title_is_not_accepted(tmdb):
    """WALL-E had the poster of "Edge of the Wall", Frozen 2 that of an Ultraman film."""
    tmdb['movies'] = [movie(1, 'Edge of the Wall', '2008-12-27')]
    assert tmdb_match.find_film('WALL-E', 2009) is None


def test_namesake_people_are_told_apart(tmdb):
    """Duncan Jones (Moon) had the photo of a stuntman of the same name."""
    tmdb['people'] = [person(1, 'Duncan Jones', ['Aquaman']), person(2, 'Duncan Jones', ['Moon'])]
    found, sure = tmdb_match.find_person('Duncan Jones', 'Moon')
    assert (found['id'], sure) == (2, True)
    assert tmdb_match.find_person('Duncan Jones', 'Warcraft') == (None, False)


def test_film_credits_win_over_the_search(tmdb):
    tmdb['people'] = [person(7, 'Sean Durkin', ['Youngblood']), person(100, 'Sean Durkin', [])]
    nest = movie(1, 'The Nest', '2020-09-18', ['Sean Durkin'])
    found, sure = tmdb_match.find_person('Sean Durkin', 'The Nest', nest, 'best-director')
    assert (found['id'], sure) == (100, True)


def test_scrape_leaves_an_unsure_match_without_picture(tmdb, capsys):
    tmdb['movies'] = [movie(1, 'Roma', '1972-03-16', ['Federico Fellini'])]
    tmdb['people'] = [person(1, 'Alfonso Cuarón', ['Something Else'], photo='/wrong.jpg')]
    data = {'best-film': [{'name': 'Roma', 'awards': {'gg': 'X'}}],
            'best-director': [{'name': 'Alfonso Cuarón', 'film': 'Roma', 'awards': {'gg': 'X'}}]}
    master_scraper.enrich_with_tmdb(data, 2019)
    assert not any(k in e for rows in data.values() for e in rows for k in ('posterPath', 'profilePath', 'tmdbId'))
    assert 'No sure TMDB match' in capsys.readouterr().out


def test_scrape_finds_picture_and_id(tmdb):
    tmdb['movies'] = [movie(5, 'Roma', '2018-11-21', ['Alfonso Cuarón'])]
    tmdb['people'] = [{**person(100, 'Alfonso Cuarón', ['Roma'], photo='/right.jpg')}]
    data = {'best-film': [{'name': 'Roma', 'awards': {'gg': 'X'}}],
            'best-director': [{'name': 'Alfonso Cuarón', 'film': 'Roma', 'awards': {'gg': 'X'}}]}
    master_scraper.enrich_with_tmdb(data, 2019)
    assert (data['best-film'][0]['tmdbId'], data['best-film'][0]['posterPath']) == (5, '/p.jpg')
    assert (data['best-director'][0]['tmdbId'], data['best-director'][0]['profilePath']) == (100, '/right.jpg')


# --- Actors and actresses --------------------------------------------------------------------

def test_bifa_supporting_actor_and_actress_in_one_list(monkeypatch):
    """2003-2005: Rosamund Pike, Samantha Morton and others were saved among the actors."""
    monkeypatch.setattr(bifa, 'fetch_page', page(
        '<table class="wikitable"><tr><th>Best Supporting Actor/Actress</th></tr><tr><td><ul>'
        '<li><b>Rosamund Pike</b> – <i>The Libertine</i></li><li>Tom Hollander – <i>The Libertine</i></li></ul></td></tr></table>'))
    monkeypatch.setattr(bifa, 'get_person_gender', {'Rosamund Pike': 1, 'Tom Hollander': 2}.get)
    data = bifa.scrape_bifa_logic('')
    assert [[(e['name'], e['role']) for e in data[c]] for c in ('best-actor', 'best-actress')] == \
        [[('Tom Hollander', 'Supporting')], [('Rosamund Pike', 'Supporting')]]


def test_actress_read_as_actor_is_moved_and_merged(monkeypatch):
    """The gender found by name was that of a namesake: the sure TMDB record decides."""
    monkeypatch.setattr(master_scraper, 'tmdb_get', lambda path: {'gender': 1})
    data = {'best-actor': [{'name': 'Tia Nomore', 'film': 'Earth Mama', 'awards': {'spirit': 'X'}, 'tmdbId': 5},
                           {'name': 'In The Oscars', 'film': 'Other', 'awards': {'oscar': 'X', 'spirit': 'X'}, 'tmdbId': 6}],
            'best-actress': [{'name': 'Tia Nomore', 'film': 'Earth Mama', 'awards': {'astra': 'X'}, 'tmdbId': 5}]}
    data = master_scraper.move_by_gender(data, 2024)
    assert [e['name'] for e in data['best-actor']] == ['In The Oscars']   # gendered awards already say it
    assert [(e['name'], e['awards']) for e in data['best-actress']] == [('Tia Nomore', {'astra': 'X', 'spirit': 'X'})]


def test_same_person_among_actors_and_actresses_blocks_the_upload():
    """2024: Lily Gladstone was an actress for one film and an actor for the other."""
    data = {'best-actor': [{'name': 'Lily Gladstone', 'film': 'The Unknown Country', 'awards': {'gotham': 'Y'}}],
            'best-actress': [{'name': 'Lily Gladstone', 'film': 'Killers of the Flower Moon', 'awards': {'oscar': 'X'}}]}
    assert any('both in best-actor and in best-actress' in i for i in find_issues(data))


def test_a_run_never_writes_the_other_seasons(tmp_path, monkeypatch):
    """The old pipeline searched pictures for every season in data/ and rewrote the past ones."""
    import scrape_and_upload
    (tmp_path / 'data').mkdir()
    past = tmp_path / 'data' / 'data_2018_2019.json'
    past.write_text('{"best-film": [{"name": "Roma", "awards": {"oscar": "X"}}]}', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(scrape_and_upload, 'scrape_year_enhanced', lambda year, parallel=True: {'best-film': []})
    monkeypatch.setattr(scrape_and_upload, 'generate_analysis_json', lambda **k: None)
    before = past.read_bytes()
    scrape_and_upload.run_full_pipeline(years=[2027], parallel=False, local_only=True)
    assert past.read_bytes() == before
