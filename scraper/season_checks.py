# -*- coding: utf-8 -*-
"""
Calendar check: has an award that should be out by now actually been scraped?

A page renamed on Wikipedia, or a layout the parser no longer reads, looks exactly like
"not announced yet". Comparing with the usual calendar tells the two apart (it is how the
renamed NYFCC page and the Cannes 2026 layout would have been noticed).
"""

from datetime import date

# award -> (nominees out by, winners out by), as (month, day); None = no separate nominees.
# Generous margins over the usual dates: this only warns, it never blocks an upload.
AWARD_DUE = {
    'cannes': (None, (9, 1)),
    'venice': (None, (9, 20)),
    'gotham': ((11, 15), (12, 12)),
    'bifa': ((11, 20), (12, 20)),
    'nyfcc': (None, (12, 20)),
    'nbr': (None, (12, 20)),
    'afi': (None, (12, 20)),
    'lafca': (None, (12, 22)),
    'astra': ((12, 22), (2, 5)),
    'spirit': ((12, 22), (3, 20)),
    'gg': ((12, 22), (1, 25)),
    'critics': ((12, 22), (1, 31)),
    'sag': ((1, 25), (3, 15)),
    'pga': ((1, 25), (3, 15)),
    'dga': ((1, 25), (3, 1)),
    'adg': ((1, 25), (3, 15)),
    'annie': ((1, 25), (3, 15)),
    'wga': ((2, 10), (3, 25)),
    'bafta': ((2, 10), (3, 5)),
    'oscar': ((2, 10), (4, 1)),
}


def _date_in_season(year, month_day):
    """(month, day) inside the season ending in `year`: September-December belong to year - 1."""
    month, day = month_day
    return date(year - 1 if month >= 9 else year, month, day)


def overdue_awards(data, year, today=None):
    """{award: reason} for the awards that should already be in the season data and are not."""
    today = today or date.today()
    listed, won = set(), set()
    for rows in (data or {}).values():
        for e in rows:
            for award, outcome in e.get('awards', {}).items():
                listed.add(award)
                if outcome == 'Y':
                    won.add(award)

    overdue = {}
    for award, (nominees, winners) in AWARD_DUE.items():
        first = nominees or winners
        if award not in listed:
            if today >= _date_in_season(year, first):
                overdue[award] = 'no results, usually out by now (page renamed or new layout?)'
        elif award not in won and today >= _date_in_season(year, winners):
            overdue[award] = 'nominees but no winner, usually announced by now'
    return overdue
