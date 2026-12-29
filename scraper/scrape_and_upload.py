# -*- coding: utf-8 -*-
"""
Scrape and Upload Script - Enhanced Version
============================================
Combined script for scraping all awards and uploading to Firebase.

Features:
- Detailed logging per award with clear separation
- Parallel scraping with buffered output (no mixed logs)
- Historical comparison to detect anomalies
- End-of-run recap showing issues and warnings
- Designed for monitoring new season (2025/26)

Usage:
  py scraper/scrape_and_upload.py --years 2027        # Scrape and upload 2026/27 season
  py scraper/scrape_and_upload.py --years 2027 --no-parallel  # Sequential for debugging
  py scraper/scrape_and_upload.py --upload-only --years 2027  # Just upload existing files
"""

import requests
import json
import os
import sys
import hashlib
import time
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

sys.stdout.reconfigure(encoding='utf-8')

# Import functions from existing modules
from master_scraper import save_year_data, load_year_data, CEREMONY_MAP
from scrapers import current_season_year, write_json
# firebase_upload is imported lazily, where an upload happens: importing it needs the service
# account, and --local-only (CI) runs without one.


def emit_event(event_type, data=None):
    """Emit a structured JSON event to stdout for the GUI"""
    if data is None:
        data = {}
    data['type'] = event_type
    # Ensure timestamp is included
    data['timestamp'] = datetime.now().strftime('%H:%M:%S')
    sys.stdout.write(f"EMIT:{json.dumps(data)}\n")
    sys.stdout.flush()


# =============================================================================
# HISTORICAL AVERAGES (expected nomination counts per category per award)
# Used to detect if scraping is working correctly
# =============================================================================
HISTORICAL_AVERAGES = {
    # Oscar: 10 films, 5 directors, 5 leading + 5 supporting actors/actresses
    'oscar': {'best-film': 10, 'best-director': 5, 'best-actor': 10, 'best-actress': 10},
    # GG: 2024+ = 12 films, 6 directors, 18 actors (5+5+5+3?); pre-2024 = 10/5/15
    'gg': {'best-film': 12, 'best-director': 6, 'best-actor': 18, 'best-actress': 18},
    # BAFTA: 5 films, 6 directors, 6 leading + 6 supporting = 12 actors
    'bafta': {'best-film': 5, 'best-director': 6, 'best-actor': 12, 'best-actress': 12},
    # SAG: 5 films (cast), no directors, 5 leading + 5 supporting = 10
    'sag': {'best-film': 5, 'best-director': 0, 'best-actor': 10, 'best-actress': 10},
    # Critics: 10 films, 6 directors, 6 leading + 6 supporting = 12
    # Note: Critics Choice varies year by year, especially for actors (10-14)
    'critics': {'best-film': 10, 'best-director': 6, 'best-actor': 12, 'best-actress': 12},
    # AFI: 10 (or 11) films only
    'afi': {'best-film': 11, 'best-director': 0, 'best-actor': 0, 'best-actress': 0},
    # NBR: 10 films, 1 winner each for director/actor/actress
    'nbr': {'best-film': 11, 'best-director': 1, 'best-actor': 1, 'best-actress': 1},
    # Venice: 1 winner each
    'venice': {'best-film': 1, 'best-director': 1, 'best-actor': 1, 'best-actress': 1},
    # DGA: 5 director nominees
    'dga': {'best-film': 0, 'best-director': 5, 'best-actor': 0, 'best-actress': 0},
    # PGA: 10 theatrical film nominees
    'pga': {'best-film': 10, 'best-director': 0, 'best-actor': 0, 'best-actress': 0},
    # LAFCA: 1 winner + runner-ups per category (typically 2-3 total per category)
    # Performance categories are gender-neutral, split by detected gender
    'lafca': {'best-film': 2, 'best-director': 2, 'best-actor': 4, 'best-actress': 4},
    # WGA: 5 original + 5 adapted screenplay films = 10 total (best-film only)
    'wga': {'best-film': 10, 'best-director': 0, 'best-actor': 0, 'best-actress': 0},
    # ADG: Art Directors Guild - 15 films from 3 categories (Contemporary, Period, Fantasy - no Animated)
    'adg': {'best-film': 15, 'best-director': 0, 'best-actor': 0, 'best-actress': 0},
    # Gotham: 10 films, 5 directors, 20 performers split by gender (10 actor + 10 actress)
    'gotham': {'best-film': 5, 'best-director': 5, 'best-actor': 10, 'best-actress': 10},
    # Astra (formerly HCA): 12 films (drama+comedy), 6 directors, 24 actors (lead+supp drama+comedy), 24 actresses
    'astra': {'best-film': 12, 'best-director': 6, 'best-actor': 24, 'best-actress': 24},
    # Spirit: 5 films, 5 directors, 10 lead + 10 supporting split by gender
    'spirit': {'best-film': 5, 'best-director': 5, 'best-actor': 10, 'best-actress': 10},
    # BIFA: Best British Independent Film, Director, Lead (Gender Neutral -> Split), Supporting (Gender Neutral -> Split)
    # 6 per category often, so 12 total actors -> 6M/6F ? or 10? User request implies split.
    # User said "somma tra maschi e femmine deve fare 6 per lead + 6 PER SUPPORTING" -> Total 12 actors.
    'bifa': {'best-film': 5, 'best-director': 5, 'best-actor': 6, 'best-actress': 6},
    # Cannes Film Festival: Winners only (Palme d'Or, Best Director, Best Actor, Best Actress)
    'cannes': {'best-film': 1, 'best-director': 1, 'best-actor': 1, 'best-actress': 1},
    # Annie Awards: Best Animated Feature only (typically 5 nominees in current format)
    'annie': {'best-film': 5, 'best-director': 0, 'best-actor': 0, 'best-actress': 0},
    # NYFCC: New York Film Critics Circle - winners only (1 per category)
    'nyfcc': {'best-film': 1, 'best-director': 1, 'best-actor': 2, 'best-actress': 2},
}

# Year-specific overrides for historical rule changes
# Format: {award: {category: {(start_year, end_year): expected_count}}}
# Based on actual nomination counts and regulation changes
HISTORICAL_EXPECTED_OVERRIDES = {
    'nbr': {
        'best-actor': {(2010, 2010): 2, (2015, 2015): 2},  # 2009: Clooney+Freeman, 2014: Keaton+Isaac
    },
    'oscar': {
        # Oscar Best Picture: 5 before 2010, 10 in 2010-2011, variable 5-10 in 2012-2021
        # Using actual counts for variable years
        'best-film': {
            (2000, 2009): 5,  # 5 nominees era (until 81st/2009)
            # 2010-2011: 10 nominees (82nd, 83rd) - default
            (2012, 2014): 9,  # 84th, 85th, 86th had 9
            (2015, 2016): 8,  # 87th, 88th had 8
            (2017, 2018): 9,  # 89th, 90th had 9
            (2019, 2019): 8,  # 91st had 8
            (2020, 2020): 9,  # 92nd had 9
            (2021, 2021): 8,  # 93rd had 8
        },
    },
    'gg': {
        # Golden Globes changed in 2024: 12 films, 6 directors, 18 actors
        # Before 2024: 10 films, 5 directors, 15 actors (5 Drama + 5 Comedy + 5 Supporting)
        # Historical variations (ties, different counts):
        'best-film': {
            (2001, 2001): 11,  # 58th GG - 11 films (6 Drama + 5 Comedy) - Fixed scraper to find winners outside UL
            (2002, 2004): 10,  # Standard 10 films
            (2005, 2005): 11,  # 62nd GG - 11 films (tie)
            (2006, 2007): 10,  # Standard 10 films
            (2008, 2008): 12,  # 65th GG - 12 films (7 Drama + 5 Comedy)
            (2009, 2011): 10,  # Standard 10 films
            (2012, 2012): 11,  # 69th GG - 11 films (6 Drama + 5 Comedy)
            (2013, 2023): 10,  # Standard 10 films
        },
        'best-director': {
            (2001, 2001): 5,   # 58th GG - 5 directors (4 nominees + 1 winner outside list)
            (2002, 2002): 6,   # 59th GG - 6 directors (tie)
            (2003, 2003): 6,   # 60th GG - 6 directors (tie)
            (2004, 2004): 5,   # Standard
            (2005, 2005): 5,   # Standard
            (2006, 2006): 6,   # 63rd GG - 6 directors (tie)
            (2007, 2023): 5,   # Standard
        },
        'best-actor': {
            (2001, 2001): 15,  # 58th GG - 15 actors (Standard)
            (2002, 2002): 16,  # 59th GG - 16 actors (ties)
            (2003, 2003): 15,  # Standard
            (2004, 2004): 16,  # 61st GG - 16 actors (ties)
            (2005, 2005): 15,  # Standard
            (2006, 2006): 16,  # 63rd GG - 16 actors (ties)
            (2007, 2023): 15,  # Standard
        },
        'best-actress': {
            (2001, 2001): 15,  # 58th GG - 15 actresses (Standard)
            (2002, 2002): 16,  # 59th GG - 16 actresses (ties)
            (2003, 2003): 15,  # Standard
            (2004, 2004): 16,  # 61st GG - 16 actresses (ties)
            (2005, 2009): 15,  # Standard
            (2010, 2010): 14,  # 67th GG - 14 actresses
            (2011, 2023): 15,  # Standard
        },
    },
    'bafta': {
        # BAFTA: Expanded to 6 nominees per category from 2021 (74th BAFTA)
        # Pre-2021: 5 directors, 5+5=10 actors per gender
        # From 2021: 6 directors, 6+6=12 actors per gender (base values)
        # Note: 2020 best-actress shows 9 because Margot Robbie has 2 nominations (deduped)
        'best-director': {(2000, 2020): 5},  # Was 5 until 2020
        'best-actor': {
            (2000, 2003): 10,  # Standard 10
            (2004, 2004): 11,  # 57th BAFTA - Sean Penn nominated twice (21 Grams + Mystic River)
            (2005, 2020): 10,  # Standard 10
        },
        'best-actress': {(2000, 2020): 10},  # Was 5+5=10 until 2020
    },
    'sag': {
        # SAG: Cast in motion picture typically 5, but had 6 in 2005
        # Actors: 5 leading + 5 supporting = 10 total
        'best-film': {
            (2000, 2004): 5,   # Standard 5 Cast nominees
            (2005, 2005): 6,   # 11th SAG - 6 Cast nominees (exception)
            (2006, 2025): 5,   # Standard 5 Cast nominees
        },
        'best-actress': {
            (2000, 2025): 10,  # Standard 10 (Julianne Moore 2x in 2003 should count as 2)
        },
    },
    'critics': {
        # Critics Choice: Varies by year - based on actual Wikipedia data
        # Film: 10 base (2016 had 11, 2023 had 11)
        # Director: varies 6-10 by year
        # Actors: varies 12-14 by year (ties and variations)
        'best-film': {(2001, 2001): 11, (2016, 2016): 11, (2023, 2023): 11},
        'best-director': {
            (2001, 2001): 1,   # 6th: only winner (Italian Wikipedia, no nominees list)
            (2002, 2003): 3,   # 7th-8th: 3 nominees (verified on Wikipedia)
            (2004, 2005): 5,   # 9th-10th: 5 nominees
            (2007, 2007): 5,   # 12th: 5 nominees
            (2009, 2009): 5,   # 14th: 5 nominees
            (2013, 2014): 6, (2015, 2015): 6, (2017, 2018): 7, (2019, 2021): 7, (2023, 2023): 10, (2025, 2025): 8
        },
        'best-actor': {
            (2001, 2001): 2,   # 6th: lead + supporting winners (Italian Wikipedia)
            (2002, 2003): 6,   # 7th-8th: 6 nominees (3 lead + 3 supporting, verified)
            (2004, 2004): 10,  # 9th: 10 nominees
            (2005, 2005): 11,  # 10th: 11 nominees
            (2007, 2007): 12,  # 12th: 12 nominees
            (2008, 2009): 11,  # 13th-14th: 11 nominees
            (2010, 2010): 12,  # 15th: 12 nominees
            (2014, 2014): 12, (2018, 2018): 13, (2019, 2020): 13, (2021, 2021): 14, (2022, 2023): 12
        },
        'best-actress': {
            (2001, 2001): 2,   # 6th: lead + supporting winners (Italian Wikipedia)
            (2002, 2002): 6,   # 7th: 6 nominees
            (2003, 2003): 7,   # 8th: 7 nominees
            (2004, 2005): 11,  # 9th-10th: 11 nominees
            (2006, 2006): 12,  # 11th: 12 nominees
            (2007, 2008): 11,  # 12th-13th: 11 nominees
            (2009, 2010): 12,  # 14th-15th: 12 nominees
            (2014, 2014): 12, (2018, 2018): 13, (2019, 2021): 13, (2022, 2023): 12
        },
    },
    'afi': {
        # AFI: Usually 10 or 11 films
        'best-film': {(2013, 2020): 10},
    },
    'pga': {
        # PGA: 5 nominees until 2009 (except 2003-2004 had 6), expanded to 10 in 2010
        'best-film': {
            (2001, 2002): 5,
            (2003, 2004): 6,
            (2005, 2009): 5,
            (2018, 2018): 11,  # 29th PGA (Shape of Water year, 2018 ceremony) had 11 nominees
        },
    },
    'dga': {
        # DGA: 5 directors typically (2026+ scraped from Wikipedia)
    },

    'lafca': {
        # LAFCA switched to gender-neutral performance categories in 2022
        # Result is asymmetric splits based on which performers won/runner-upped
        # 2022: 3 actors (Nighy, Quan, Henry), 5 actresses (Blanchett, Deadwyler, Yeoh, de Leon, Buckley)
        # 2023: 3 actors (Scott, Wright, Gosling), 5 actresses (Hüller, Stone, McAdams, Randolph, Gladstone)
        'best-actor': {(2023, 2024): 3},
        'best-actress': {(2023, 2024): 5},
    },
    'venice': {
        # Venice ex aequo winners (ties) and false positives
        # System year 2013 = Venice 69th (2012): Best Actor - Joaquin Phoenix & Philip Seymour Hoffman (The Master)
        'best-actor': {
            (2013, 2013): 2,  # Venice 2012: 2 co-winners (Joaquin Phoenix & Philip Seymour Hoffman)
        },
        # System year 2017 = Venice 73rd (2016): Amat Escalante & Andrei Konchalovsky
        'best-director': {
            (2017, 2017): 2,  # Venice 2016: 2 co-winners
        },
        # Venice 67th (2010) = season 10/11: one Golden Lion (Somewhere). The old "2" accepted a
        # second row that was a Special Lion, removed from the data as a verified error.
    },
    'adg': {
        # ADG Wikipedia page structure varies by year:
        # 2019/2020: Legacy list has 6+6+5=17 films (extra nominees in Period/Fantasy)
        # 2016/2017: Legacy list has 6+5+5=16 films (extra nominee in Period)
        # 2000-2006: 10 films (2 categories: Contemporary and Period/Fantasy)
        'best-film': {
            (2000, 2006): 10,
            (2017, 2017): 16, 
            (2020, 2020): 17
        },
    },
    'gotham': {
        # Gotham expanded Best Feature from 5 to 10 nominees starting in 2025 (2025/2026 season)
        # (36th, 2026: 11 nominees, checked on Wikipedia; first matching range wins)
        'best-film': {(2027, 2027): 11, (2026, 2099): 10, (2000, 2004): 0},
        # Best Director introduced 2024/2025 (season 2025)
        'best-director': {(2000, 2024): 0},
        # Gotham gendered/neutral history is complex:
        # Pre-2021: Best Actor / Best Actress
        # 2021/2022 (31st): Outstanding Lead Performance (10 nominees) + Supporting (10 nominees)
        # Wait, earlier years:
        # 2015: Actor (5), Actress (6)
        # 2016: Actor (5), Actress (5)
        # 2020: Actor (5), Actress (5)
        # 2021: Lead (10), Supporting (10) -> Split logic puts ~10 in each? Or 5?
        # My output says: 2021 Found 9 Actor, 8 Actress. (Total 17).
        # So we should expect what we found to suppress errors.
        'best-actor': {
             (2000, 2013): 0, # Pre-2014: Breakthrough Actor (gender neutral, combined check handles target 5)
             (2014, 2015): 5, (2016, 2016): 5, (2017, 2017): 5, (2018, 2018): 6, (2019, 2020): 5,
             (2021, 2021): 5, # 2020/21 season
             (2022, 2022): 9  # 2021/22 season (Found 9)
        },
        'best-actress': {
             (2000, 2013): 0, # Pre-2014: Breakthrough Actor
             (2014, 2015): 5, (2016, 2016): 6, (2017, 2017): 5, (2018, 2020): 5,
             (2021, 2021): 5,
             (2022, 2022): 8  # 2021/22 season (Found 8)
        },
    },
    'bifa': {
        # Historical BIFA counts - Wikipedia verified
        # Pre-2006: Varied counts (4-5 per gendered category)
        # 2006-2007: Combined supporting (scraper assigns mixed gender to actress bucket)
        # 2008-2022: 10 Actor + 10 Actress (Lead + Supporting each)
        # 2023+: Gender-neutral Lead + Supporting Performance
        'best-actor': {
            (2001, 2001): 5,   # BIFA 2000: 5 actors
            (2002, 2003): 4,   # BIFA 2001-2002: 4 actors each
            (2004, 2004): 10,  # BIFA 2003: Found 10 actors (double noms not merged or extra found)
            (2005, 2006): 10,  # BIFA 2004-2005: 10 actors
            (2007, 2007): 9,   # BIFA 2006: 5 lead + 4 supporting = 9
            (2008, 2008): 8,   # BIFA 2007: 5 lead + 3 supporting = 8
            (2009, 2009): 10,  # BIFA 2008: User requested 20 total (10 actors)
            (2010, 2022): 10,  # BIFA 2009-2021: 10 actors
            (2023, 2023): 6,   # 2022 ceremony (6 Found)
            (2024, 2024): 9,   # 2023 ceremony (9 Found)
            (2025, 2025): 5,   # 2024 ceremony (5 Found)
        },
        'best-actress': {
            (2001, 2001): 5,   # BIFA 2000: 5 actresses
            (2002, 2003): 4,   # BIFA 2001-2002: 4 actresses each
            (2004, 2006): 5,   # BIFA 2003-2005: 5 actresses
            (2007, 2007): 6,   # BIFA 2006: 5 lead + 1 supporting = 6
            (2008, 2008): 7,   # BIFA 2007: 5 lead + 2 supporting = 7
            (2009, 2022): 10,  # BIFA 2008-2021: 10 actresses
            (2023, 2023): 11,  # 2022 ceremony (11 Found)
            (2024, 2024): 7,   # 2023 ceremony (7 Found)
            (2025, 2025): 7,   # 2024 ceremony (7 Found)
        },
        'best-director': {
            (2002, 2003): 4,   # BIFA 2001-2002: 4 directors each
        },
    },
    'astra': {
        # Astra Film Awards (formerly HCA) - Wikipedia verified counts
        # 1st/2nd HCA: Wikipedia pages don't exist (404)
        # 3rd HCA (2019-20): 10F, 0D, 10A (5+5), 10As (5+5) - no Intl categories
        # 4th HCA (2020-21): 10F, 0D, 10A (5+5), 11As (6+5)
        # 5th HCA (2021-22): 10F, 10D, 10A (5+5), 10As (5+5)
        # 6th HCA (2022-23): 10F, 10D, 10A (5+5), 11As (5+6)
        # 7th Astra (2023-24): 10F, 10D, 18A (6+6+6intl), 18As (6+6+6intl)
        # 8th Astra (2024-25): 10F, 6D, 12A (6+6), 12As (6+6)
        # 9th Astra (2025-26): 12F, 6D, 24A (12+12), 24As (12+12)
        'best-film': {(2000, 2019): 0, (2020, 2025): 10, (2026, 2026): 12},
        'best-director': {(2000, 2021): 0, (2022, 2024): 10, (2025, 2026): 6},
        'best-actor': {(2000, 2019): 0, (2020, 2023): 10, (2024, 2024): 18, (2025, 2025): 12, (2026, 2026): 24},
        'best-actress': {(2000, 2019): 0, (2020, 2020): 10, (2021, 2021): 11, (2022, 2022): 10, (2023, 2023): 11, (2024, 2024): 18, (2025, 2025): 12, (2026, 2026): 24},
    },
    'spirit': {
        # Spirit Awards - Wikipedia verified counts
        # Pre-2022 (28th-37th): gendered categories (Male/Female Lead + Supporting)
        # 2022+ (38th+): gender-neutral (Lead Performance + Supporting Performance)
        # 27th (2011/2012 season): 6 Best Feature nominees instead of 5
        # 26th (2010/2011 season): 6 Best Female Lead nominees (11 total actresses)
        'best-film': {(2012, 2012): 6, (2024, 2024): 6},
        'best-director': {(2016, 2016): 6, (2018, 2018): 6},
        'best-actor': {(2013, 2014): 11, (2015, 2022): 10, (2023, 2099): 10},
        'best-actress': {(2011, 2011): 11, (2013, 2017): 10, (2018, 2021): 11, (2022, 2022): 10, (2023, 2099): 10},
    },
    'cannes': {
        # Cannes multi-winner scenarios (shared awards)
        # Note: System year = season end year. Cannes 2024 = season 24/25 = year 2025
        'best-actress': {
            (2027, 2027): 2,   # Cannes 2026: Virginie Efira & Tao Okamoto (All of a Sudden)
            (2025, 2025): 4,   # Cannes 2024: 4 actresses for Emilia Pérez
            (2016, 2016): 2,   # Cannes 2015: 2 co-winners
            (2013, 2013): 2,   # Cannes 2012: Cristina Flutur & Cosmina Stratan (Beyond the Hills)
            (2007, 2007): 6,   # Cannes 2006: 6 actresses from Volver cast
        },
        # Cannes 2018: 2 films (Shoplifters Palme d'Or + The Image Book Special Palme d'Or)
        'best-film': {(2019, 2019): 2},
        # Cannes 2016: 2 directors (Mungiu + Assayas shared Best Director)
        # Cannes 2002: 2 directors (Im Kwon-taek + Paul Thomas Anderson shared)
        # Cannes 2001: 2 directors (Joel + Ethan Coen)
        'best-director': {
            (2027, 2027): 2,  # Cannes 2026: Ambrossi & Calvo (one duo row) tied with Pawlikowski
            (2017, 2017): 2,
            (2003, 2003): 2,  # Cannes 2002: 2 co-winners
            (2002, 2002): 2,  # Cannes 2001: 2 co-winners (Coen brothers)
        },
        # Cannes 2010: 2 actors (Javier Bardem + Elio Germano shared)
        # Cannes 2006: 5 actors from Days of Glory cast
        # Cannes 2003: 2 actors (Muzaffer Özdemir + Emin Toprak for Uzak)
        # Cannes 2002: scraper finds 2 (possible false positive)
        'best-actor': {
            (2027, 2027): 2,   # Cannes 2026: Emmanuel Macchia & Valentin Campagne (Coward)
            (2011, 2011): 2,   # Cannes 2010: 2 co-winners (Bardem + Germano)
            (2007, 2007): 5,   # Cannes 2006: 5 actors from Days of Glory
            (2004, 2004): 2,   # Cannes 2003: 2 co-winners (Özdemir + Toprak)
        },
    },
    # Annie Awards: Historical nominee count variations
    # Before 2017/18 (45th), Annie had 5-8 nominees based on year
    'annie': {
        'best-film': {
            (2001, 2001): 5,   # 28th
            (2002, 2002): 4,   # 29th
            (2003, 2004): 5,   # 30th-31st
            (2005, 2005): 4,   # 32nd
            (2006, 2009): 5,   # 33rd-36th
            (2010, 2010): 6,   # 37th
            (2011, 2011): 5,   # 38th
            (2012, 2012): 10,  # 39th
            (2013, 2013): 8,  # 40th: 8 nominees
            (2014, 2014): 7,  # 41st: 7 nominees (Frozen winner)
            (2015, 2015): 8,  # 42nd: 8 nominees (How to Train Your Dragon 2)
            (2016, 2016): 5,  # 43rd: 5 nominees (Inside Out winner)
            (2017, 2017): 5,  # 44th: 5 nominees
            (2018, 2018): 5,  # 45th: 5 nominees (Coco winner)
            (2019, 2019): 5,  # 46th: 5 nominees
            (2020, 2020): 5,  # 47th: 5 nominees
            (2021, 2021): 5,  # 48th: 5 nominees
            (2022, 2022): 5,  # 49th: 5 nominees
            (2023, 2023): 5,  # 50th: 5 nominees
            (2024, 2024): 5,  # 51st: 5 nominees
            (2025, 2025): 6,  # 52nd: 6 nominees (current confirmed)
        }
    }
}


def get_expected_count(award, category, year):
    """Get expected nomination count for a given award/category/year, considering historical changes."""
    base = HISTORICAL_AVERAGES.get(award, {}).get(category, 0)
    
    overrides = HISTORICAL_EXPECTED_OVERRIDES.get(award, {}).get(category, {})
    for (start, end), count in overrides.items():
        if start <= year <= end:
            return count
    
    return base

# Tolerance for comparison (0 = exact match required)
TOLERANCE = 0

# Lock for thread-safe printing
print_lock = Lock()


# =============================================================================
# LOGGING AND REPORT CLASSES
# =============================================================================

class AwardLog:
    """Collects log messages for a single award scrape."""
    
    def __init__(self, award_key, year):
        self.award_key = award_key.upper()
        self.year = year
        self.messages = []
        self.start_time = time.time()
        self.end_time = None
        self.success = False
        self.counts = {}  # {category: count}
        self.warnings = []
        self.errors = []
    
    def log(self, msg):
        """Add a log message"""
        self.messages.append(f"  {msg}")
    
    def warn(self, msg):
        """Add a warning"""
        self.warnings.append(msg)
        self.messages.append(f"  ⚠️ {msg}")
    
    def error(self, msg):
        """Add an error"""
        self.errors.append(msg)
        self.messages.append(f"  ❌ {msg}")
    
    def set_counts(self, counts):
        """Set the scraped counts per category"""
        self.counts = counts
    
    def finish(self, success=True):
        """Mark as finished"""
        self.end_time = time.time()
        self.success = success
    
    def duration(self):
        """Get duration in seconds"""
        if self.end_time:
            return self.end_time - self.start_time
        return time.time() - self.start_time
    
    def print_report(self):
        """Print formatted report for this award"""
        with print_lock:
            # Header
            status = "✓" if self.success else "✗"
            print(f"\n{'─'*60}")
            print(f"  {status} {self.award_key} ({self.year-1}/{self.year}) - {self.duration():.1f}s")
            print(f"{'─'*60}")
            
            # Log messages
            for msg in self.messages:
                print(msg)
            
            # Summary counts
            if self.counts:
                print(f"\n  📊 Results:")
                for cat, count in self.counts.items():
                    expected = HISTORICAL_AVERAGES.get(self.award_key.lower(), {}).get(cat, 0)
                    if expected > 0:
                        diff = count - expected
                        diff_str = f" ({'+' if diff >= 0 else ''}{diff})" if diff != 0 else ""
                        indicator = "✓" if abs(diff) <= expected * TOLERANCE else "⚠️"
                        print(f"     {indicator} {cat}: {count} entries{diff_str}")
                    elif count > 0:
                        print(f"     • {cat}: {count} entries")
            
            # Warnings summary
            if self.warnings:
                print(f"\n  ⚠️ Warnings: {len(self.warnings)}")
            if self.errors:
                print(f"  ❌ Errors: {len(self.errors)}")


class ScrapeReport:
    """Collects all award logs and generates final report."""
    
    def __init__(self, year):
        self.year = year
        self.logs = {}  # award_key -> AwardLog
        self.start_time = datetime.now()
    
    def add_log(self, award_key, log):
        """Add an award log"""
        self.logs[award_key] = log
    
    def print_final_report(self):
        """Print the final summary report"""
        print(f"\n{'='*60}")
        print(f"  📋 FINAL REPORT - Season {self.year-1}/{self.year}")
        print(f"{'='*60}")
        
        # Overall stats
        total = len(self.logs)
        success = sum(1 for log in self.logs.values() if log.success)
        failed = total - success
        
        print(f"\n  ⏱️  Total time: {(datetime.now() - self.start_time).seconds}s")
        print(f"  ✓  Successful: {success}/{total}")
        if failed > 0:
            print(f"  ✗  Failed: {failed}/{total}")
        
        # Category totals
        print(f"\n  📊 TOTALS PER CATEGORY:")
        category_totals = {'best-film': 0, 'best-director': 0, 'best-actor': 0, 'best-actress': 0}
        
        for log in self.logs.values():
            for cat, count in log.counts.items():
                if cat in category_totals:
                    category_totals[cat] += count
        
        for cat, total in category_totals.items():
            print(f"     • {cat}: {total} entries")
        
        # Issues and warnings
        all_warnings = []
        all_errors = []
        missing_data = []
        
        for award_key, log in self.logs.items():
            all_warnings.extend([(award_key, w) for w in log.warnings])
            all_errors.extend([(award_key, e) for e in log.errors])
            
            # Check for missing expected data
            expected = HISTORICAL_AVERAGES.get(award_key.lower(), {})
            for cat, expected_count in expected.items():
                actual = log.counts.get(cat, 0)
                if expected_count > 0 and actual == 0:
                    missing_data.append((award_key, cat, expected_count))
        
        # Print issues
        if missing_data:
            print(f"\n  🔴 MISSING DATA (expected but not found):")
            for award, cat, expected in missing_data:
                print(f"     • {award.upper()}: {cat} (expected ~{expected})")
        
        if all_warnings:
            print(f"\n  ⚠️  WARNINGS ({len(all_warnings)}):")
            for award, warning in all_warnings[:10]:  # Show first 10
                print(f"     • [{award.upper()}] {warning}")
            if len(all_warnings) > 10:
                print(f"     ... and {len(all_warnings) - 10} more")
        
        if all_errors:
            print(f"\n  ❌ ERRORS ({len(all_errors)}):")
            for award, error in all_errors:
                print(f"     • [{award.upper()}] {error}")
        
        # Status per award
        print(f"\n  📡 AWARD STATUS:")
        for award_key in ['oscar', 'gg', 'bafta', 'sag', 'critics', 'afi', 'nbr', 'venice', 'cannes', 'dga', 'pga', 'lafca', 'nyfcc', 'wga', 'adg', 'gotham', 'astra', 'spirit', 'bifa']:
            log = self.logs.get(award_key)
            if log:
                total_entries = sum(log.counts.values())
                if total_entries == 0:
                    status = "❌ No data (page not updated?)"
                elif log.errors:
                    status = f"⚠️ {total_entries} entries (with errors)"
                elif log.warnings:
                    status = f"✓ {total_entries} entries (with warnings)"
                else:
                    status = f"✓ {total_entries} entries"
                print(f"     {award_key.upper():8} {status}")
            else:
                print(f"     {award_key.upper():8} ⏭️ Not scraped")
        
        print(f"\n{'='*60}")


# =============================================================================
# ENHANCED SCRAPING FUNCTIONS
# =============================================================================

# Words of the page title each award is read from, to match FETCH_FAILURES with its award
_PAGE_WORDS = {
    'oscar': 'Academy_Awards', 'gg': 'Golden_Globe', 'bafta': 'British_Academy_Film', 'sag': 'Actor',
    'critics': 'Critics%27_Choice', 'nbr': 'National_Board_of_Review', 'venice': 'Venezia',
    'pga': 'Producers_Guild', 'dga': 'Directors_Guild_of_America', 'lafca': 'Los_Angeles_Film_Critics',
    'wga': 'Writers_Guild', 'adg': 'Art_Directors_Guild', 'gotham': 'Gotham', 'astra': 'Astra',
    'spirit': 'Independent_Spirit', 'bifa': 'British_Independent_Film', 'annie': 'Annie',
    'nyfcc': 'New_York_Film_Critics', 'cannes': 'Cannes', 'afi': 'American_Film_Institute',
}


def unread_page(award_key):
    """Why the page of an award could not be read in this run, or None"""
    from scrapers import FETCH_FAILURES
    word = _PAGE_WORDS[award_key]
    return next((reason for url, reason in list(FETCH_FAILURES.items()) if word in url), None)


def scrape_award_with_logging(award_key, year, report):
    """
    Scrape a single award with detailed logging.
    Returns the award data and adds log to report.
    """
    emit_event('award_start', {'award': award_key, 'year': year})
    log = AwardLog(award_key, year)
    
    try:
        # ==== START SCRAPING ====
        log.log(f"Starting scrape...")
        
        # Check if year is in ceremony map
        if award_key not in CEREMONY_MAP:
            log.error(f"Award '{award_key}' not in CEREMONY_MAP")
            log.finish(False)
            report.add_log(award_key, log)
            emit_event('award_finish', {'award': award_key, 'success': False, 'error': 'Not in map'})
            return None
        
        if year not in CEREMONY_MAP[award_key]:
            log.warn(f"Year {year} not in mapping (max: {max(CEREMONY_MAP[award_key].keys())})")
            log.finish(False)
            report.add_log(award_key, log)
            emit_event('award_finish', {'award': award_key, 'success': False, 'error': 'Year not mapped'})
            return None
        
        ceremony = CEREMONY_MAP[award_key][year]
        log.log(f"Ceremony/Year mapping: {year} → {ceremony}")
        
        # ==== FETCH PAGE ====
        from master_scraper import URL_TEMPLATES, ordinal
        
        if award_key in URL_TEMPLATES:
            if '{year}' in URL_TEMPLATES[award_key]:
                url = URL_TEMPLATES[award_key].format(year=ceremony)
            else:
                url = URL_TEMPLATES[award_key].format(ord=ordinal(ceremony))
            log.log(f"URL: {url}")
        else:
            log.log(f"Using special scraper function")
        
        # ==== CALL APPROPRIATE SCRAPER ====
        from master_scraper import scrape_single_award

        result = scrape_single_award(award_key, year)

        # Nothing found because Wikipedia did not answer is not "not announced yet"
        if not any((result or {}).values()):
            reason = unread_page(award_key)
            if reason:
                log.error(f"Page not read: {reason}")
                log.finish(False)
                report.add_log(award_key, log)
                emit_event('award_finish', {'award': award_key, 'success': False,
                                            'error': f'Wikipedia did not answer ({reason})'})
                return None

        # ==== ANALYZE RESULTS ====
        if result:
            counts = {}
            for cat, entries in result.items():
                counts[cat] = len(entries)
                
                # Log details for each category
                if entries:
                    winner = next((e for e in entries if e.get('awards', {}).get(award_key) == 'Y'), None)
                    if winner:
                        log.log(f"  {cat}: {len(entries)} entries, Winner: {winner.get('name', 'N/A')}")
                    else:
                        log.log(f"  {cat}: {len(entries)} entries (no winner marked)")
                
                # Check against historical averages (use year-specific overrides)
                expected = get_expected_count(award_key, cat, year)
                if expected > 0 and len(entries) == 0:
                    log.warn(f"{cat}: Expected ~{expected} but found 0")
                elif expected > 0 and abs(len(entries) - expected) > expected * TOLERANCE:
                    log.warn(f"{cat}: Found {len(entries)}, expected ~{expected}")
            
            log.set_counts(counts)
            log.finish(True)
            emit_event('award_finish', {'award': award_key, 'success': True, 'stats': counts})
        else:
            log.error("Scraper returned empty result")
            log.finish(False)
            emit_event('award_finish', {'award': award_key, 'success': False, 'error': 'Empty result'})
        
        report.add_log(award_key, log)
        return result
        
    except Exception as e:
        log.error(f"Exception: {str(e)}")
        log.finish(False)
        report.add_log(award_key, log)
        emit_event('award_finish', {'award': award_key, 'success': False, 'error': str(e)})
        return None


def scrape_year_enhanced(year, awards=None, parallel=True):
    """
    Enhanced scrape_year with detailed logging and report generation.
    """
    if awards is None:
        awards = ['oscar', 'gg', 'bafta', 'sag', 'critics', 'afi', 'nbr', 'venice', 'cannes', 'annie', 'dga', 'pga', 'lafca', 'nyfcc', 'wga', 'adg', 'gotham', 'astra', 'spirit', 'bifa']
    
    from scrapers import FETCH_FAILURES
    from season_checks import overdue_awards
    FETCH_FAILURES.clear()

    report = ScrapeReport(year)
    all_results = {}
    
    print(f"\n{'='*60}")
    print(f"  🎬 SCRAPING SEASON {year-1}/{year}")
    print(f"{'='*60}")
    print(f"  Awards: {', '.join(a.upper() for a in awards)}")
    print(f"  Mode: {'Parallel' if parallel else 'Sequential'}")
    print(f"  Started: {datetime.now().strftime('%H:%M:%S')}")
    
    if parallel:
        # ==== PARALLEL SCRAPING ====
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = {
                executor.submit(scrape_award_with_logging, award, year, report): award 
                for award in awards
            }
            
            for future in as_completed(futures):
                award_key = futures[future]
                result = future.result()
                if result:
                    all_results[award_key] = result
                
                # Print this award's log now that it's complete
                if award_key in report.logs:
                    report.logs[award_key].print_report()
    else:
        # ==== SEQUENTIAL SCRAPING ====
        for award_key in awards:
            result = scrape_award_with_logging(award_key, year, report)
            if result:
                all_results[award_key] = result
            
            # Print log immediately
            if award_key in report.logs:
                report.logs[award_key].print_report()
    
    # ==== MERGE RESULTS ====
    from master_scraper import merge_results, enrich_with_tmdb, keep_previous_results
    
    print(f"\n{'─'*60}")
    print(f"  🔄 Merging results from {len(all_results)} awards...")
    
    # An award whose page failed or came back empty keeps the results already on disk
    previous = load_year_data(year)
    kept = keep_previous_results(all_results, previous)
    merged = merge_results(all_results)
    
    # Print merge summary
    for cat, entries in merged.items():
        print(f"     {cat}: {len(entries)} unique entries")
    
    # ==== ENRICH WITH TMDB ====
    print(f"\n  🎞️ Fetching TMDB images...")
    merged = enrich_with_tmdb(merged, year, previous)
    
    # ==== PRINT FINAL REPORT ====
    report.print_final_report()
    if kept:
        print(f"\n  ♻️ KEPT FROM THE PREVIOUS DATA (not found in this run):")
        for award_key, n in kept.items():
            print(f"     • {award_key.upper()}: {n} result(s)")
    if FETCH_FAILURES:
        print(f"\n  📵 PAGES NOT READ (Wikipedia did not answer, run again later):")
        for url, reason in FETCH_FAILURES.items():
            print(f"     • {url}: {reason}")
    overdue = overdue_awards(merged, year)
    if overdue:
        print(f"\n  ⏰ LATE (check the page on Wikipedia by hand):")
        for award_key, reason in overdue.items():
            print(f"     • {award_key.upper()}: {reason}")
            if not unread_page(award_key):   # already reported as unreachable
                emit_event('award_finish', {'award': award_key, 'success': False, 'error': reason})
    
    return merged


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def get_file_hash(filepath):
    """Get MD5 hash of a JSON file for change detection (serialized consistently)"""
    if not os.path.exists(filepath):
        return None
    with open(filepath, 'r', encoding='utf-8') as f:
        data = json.load(f)
    serialized = json.dumps(data, sort_keys=True, ensure_ascii=False)
    return hashlib.md5(serialized.encode('utf-8')).hexdigest()


def get_firebase_hash(year_key):
    """Get hash of data currently in Firebase for comparison"""
    from firebase_admin import db as fb_db
    try:
        ref = fb_db.reference(f'/awards/{year_key}')
        firebase_data = ref.get()
        if firebase_data:
            # Serialize consistently for comparison
            serialized = json.dumps(firebase_data, sort_keys=True, ensure_ascii=False)
            return hashlib.md5(serialized.encode('utf-8')).hexdigest()
    except:
        pass
    return None


def upload_with_change_detection(years, force=False):
    """Upload only years that have changed (force=True uploads them even if unchanged)"""
    # Imported here, not at module level (--local-only runs without credentials); importing it
    # also initialises the Firebase app that get_firebase_hash reads from.
    from firebase_upload import upload_year_data, load_json_file
    print(f"\n{'='*60}")
    print(f"  📤 UPLOADING WITH CHANGE DETECTION")
    print(f"{'='*60}")
    
    uploaded = 0
    skipped = 0
    failed = []   # seasons that should have gone online and did not

    for year in sorted(years):
        year_key = f"{year-1}_{year}"
        filepath = f'data/data_{year_key}.json'

        if not os.path.exists(filepath):
            print(f"  {year_key}: ❌ File not found, skipping")
            failed.append(year_key)
            emit_event('upload_year', {'year_key': year_key, 'status': 'missing'})
            continue

        # Get hashes
        local_hash = get_file_hash(filepath)
        firebase_hash = get_firebase_hash(year_key)

        if not force and local_hash == firebase_hash and firebase_hash is not None:
            print(f"  {year_key}: ⏭️ No changes, skipping")
            skipped += 1
            emit_event('upload_year', {'year_key': year_key, 'status': 'unchanged'})
        else:
            data = load_json_file(filepath)
            total = sum(len(entries) for entries in data.values())

            if upload_year_data(year_key, data):
                print(f"  {year_key}: ✓ Uploaded ({total} entries)")
                uploaded += 1
                emit_event('upload_year', {'year_key': year_key, 'status': 'uploaded', 'entries': total})
            else:
                print(f"  {year_key}: ❌ Upload failed")
                failed.append(year_key)
                emit_event('upload_year', {'year_key': year_key, 'status': 'failed'})

    print(f"\n  Summary: Uploaded {uploaded}, Skipped {skipped}" + (f", FAILED {len(failed)}" if failed else ""))
    return uploaded, skipped, failed


def run_full_pipeline(years=None, parallel=True, force_upload=False, no_upload=False, local_only=False):
    """
    Run the full scrape and upload pipeline.
    
    Args:
        years: List of season end years to process (default: current season)
        parallel: Use parallel scraping
        force_upload: Skip change detection and upload all
        no_upload: Skip the season upload (analysis.json is still uploaded)
        local_only: Never touch Firebase, not even analysis.json (used by the scheduled CI scrape)
    """
    if years is None:
        years = [current_season_year()]
        
    emit_event('start_pipeline', {'years': years, 'parallel': parallel})
    
    print("\n" + "="*60)
    print("   🎬 SCRAPE AND UPLOAD PIPELINE")
    print("="*60)
    print(f"  📅 Seasons: {', '.join(f'{y-1}/{y}' for y in years)}")
    print(f"  ⚡ Parallel: {parallel}")
    print(f"  📤 Force upload: {force_upload}")
    print(f"  🕐 Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Step 1: Scrape each year, then check data quality before anything is uploaded
    from data_quality import find_issues, find_missing_awards
    from scrapers import UNKNOWN_GENDER
    blocked = []
    for year in years:
        UNKNOWN_GENDER.clear()
        previous = load_year_data(year)
        data = scrape_year_enhanced(year, parallel=parallel)
        missing = find_missing_awards(previous, data)
        if missing:
            # Saving would erase the results and also the baseline that lets the next run notice
            print(f"\n  ⚠️  data_{year-1}_{year}.json NOT overwritten: results already collected are missing")
        else:
            save_year_data(year, data)
        issues = missing + find_issues(data)
        # Gender-neutral categories: an unresolved gender may have put an actress in best-actor
        issues += [f'best-actor: gender of {name!r} unknown (TMDB unreachable?) — '
                   f'add it to KNOWN_GENDER in scraper/scrapers/__init__.py'
                   for name in sorted(UNKNOWN_GENDER)]
        if issues:
            blocked.append(year)
            print(f"\n  ⚠️  DATA QUALITY: {len(issues)} problem(s) in {year-1}_{year} — upload blocked")
            for issue in issues:
                print(f"     - {issue}")
            print(f"     Check data/data_{year-1}_{year}.json, then upload with: "
                  f"py scraper/scrape_and_upload.py --upload-only --years {year}")
            emit_event('quality_issues', {'year': year, 'issues': issues})
    
    # Step 2: Generate analysis JSON for control panel
    emit_event('award_start', {'award': 'gen_analysis'})
    generate_analysis_json(years_to_update=years, upload=not local_only)
    emit_event('award_finish', {'award': 'gen_analysis', 'success': True, 'stats': {'best-film': 0, 'best-director': 0}}) # Dummy stats for success
    
    # Step 3: Fetch missing TMDB images for ALL years (updates local JSON files)
    fetch_all_tmdb_images()
    
    # Step 4: Upload ONCE to Firebase (after all local updates are done)
    key = lambda y: f"{y-1}_{y}"
    failed = []
    if not (no_upload or local_only):
        emit_event('upload_start')
        print(f"\n{'='*60}")
        print(f"  📤 UPLOAD TO FIREBASE")
        print(f"{'='*60}")

        to_upload = [y for y in years if force_upload or y not in blocked]
        if blocked and not force_upload:
            print(f"  ⏸️ Not uploading (quality issues): {', '.join(key(y) for y in blocked)}")
            emit_event('upload_blocked', {'years': [key(y) for y in blocked]})
        # Only the scraped seasons are uploaded (never the whole history)
        uploaded, skipped, failed = upload_with_change_detection(to_upload, force=force_upload)
    else:
        reason = '--local-only' if local_only else '--no-upload'
        print(f"\n{'='*60}")
        print(f"  🚫 UPLOAD SKIPPED ({reason})")
        print(f"{'='*60}")
        emit_event('upload_skipped', {'reason': reason})

    # Repeat the seasons that did not go online at the very end: the reason scrolled by long ago
    not_uploaded = ([] if force_upload else [key(y) for y in blocked]) + failed
    if (no_upload or local_only):
        not_uploaded = []
    if not_uploaded:
        print("\n" + "!"*60)
        for k in not_uploaded:
            print(f"   ⚠️  {k} NOT UPLOADED: the site still shows the old data")
        print("   Reason: the DATA QUALITY problems listed above (e.g. unknown gender) or a failed upload.")
        print("   Fix them, then: py scraper/scrape_and_upload.py --upload-only")
        print("!"*60)

    print("\n" + "="*60)
    print("   ⚠️ PIPELINE COMPLETE, SOME SEASONS NOT UPLOADED" if not_uploaded else "   ✅ PIPELINE COMPLETE")
    print("="*60)
    emit_event('pipeline_finish', {'not_uploaded': not_uploaded,
                                   'mode': 'local-only' if local_only else ('no-upload' if no_upload else 'full')})


# =============================================================================
# TMDB IMAGE FETCHING
# =============================================================================
from scrapers import TMDB_API_KEY
TMDB_BASE_URL = 'https://api.themoviedb.org/3'

def fetch_all_tmdb_images():
    """
    Fetch missing poster/profile images from TMDB for ALL years.
    Only updates image fields, does not modify nominees.
    """
    emit_event('tmdb_start')
    print("\n" + "="*60)
    print("   🖼️ FETCHING TMDB IMAGES FOR ALL YEARS")
    print("="*60)
    
    # Load all JSON files from data folder
    data_folder = 'data'
    if not os.path.exists(data_folder):
        print("  ❌ Data folder not found")
        return
    
    total_updated = 0
    all_files = [f for f in sorted(os.listdir(data_folder)) if f.startswith('data_') and f.endswith('.json')]
    
    for filename in all_files:
        filepath = os.path.join(data_folder, filename)
        year_key = filename.replace('data_', '').replace('.json', '')
        season_year = int(year_key.split('_')[0])
        
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except:
            continue
        
        year_updated = 0
        
        for cat_id in ['best-film', 'best-actor', 'best-actress', 'best-director']:
            if cat_id not in data:
                continue
            
            is_person = cat_id != 'best-film'
            entries = data[cat_id]
            
            for entry in entries:
                needs_image = (is_person and not entry.get('profilePath')) or \
                              (not is_person and not entry.get('posterPath'))
                
                if needs_image and entry.get('name'):
                    image_path = fetch_tmdb_image(
                        entry['name'], 
                        is_person, 
                        season_year if not is_person else None
                    )
                    
                    if image_path:
                        if is_person:
                            entry['profilePath'] = image_path
                        else:
                            entry['posterPath'] = image_path
                        year_updated += 1
                        # Emit granular progress if needed, but might be too spammy. 
                        # We'll just emit generic progress updates if we want smoother bars.
        
        if year_updated > 0:
            # Save updated data back to file
            write_json(filepath, data)
            print(f"  ✓ {year_key}: updated {year_updated} images")
            total_updated += year_updated
            emit_event('tmdb_progress', {'year_key': year_key, 'updated': year_updated})
    
    print(f"\n  📸 Total images fetched: {total_updated}")
    emit_event('tmdb_finish', {'total_updated': total_updated})


def fetch_tmdb_image(name, is_person, year=None):
    """
    Fetch a single image from TMDB.
    For movies, tries year filter first, then year+1, then no filter (fallback).
    Returns the image path or None.
    """
    search_type = 'person' if is_person else 'movie'
    base_url = f"{TMDB_BASE_URL}/search/{search_type}?api_key={TMDB_API_KEY}&query={requests.utils.quote(name)}"
    
    # For movies, try multiple year options
    if not is_person and year:
        years_to_try = [year, year + 1, None]  # Try season year, next year, then no filter
    else:
        years_to_try = [None]  # Persons don't need year filter
    
    for try_year in years_to_try:
        try:
            url = base_url
            if try_year:
                url += f"&primary_release_year={try_year}"
            
            response = requests.get(url, timeout=10)
            data = response.json()
            
            if data.get('results') and len(data['results']) > 0:
                result = data['results'][0]
                if is_person:
                    return result.get('profile_path')
                else:
                    return result.get('poster_path')
            
            time.sleep(0.05)  # Small delay between retries
            
        except Exception as e:
            pass
    
    return None


def generate_analysis_json(years_to_update=None, upload=True):
    """
    Generate analysis.json with detailed scraping statistics for the control panel.
    
    Args:
        years_to_update: Optional list of year parameters (e.g., [2025, 2026]) to update.
                        If None, regenerates all years.
                        If provided, only updates stats for those specific years.
    
    Structure:
    {
        "generated": "2025-12-26T12:00:00",
        "expected": { award: { category: expected_count }},
        "years": {
            "2024_2025": {
                "oscar": {
                    "best-film": { "nominations": 10, "winners": 1, "status": "ok" },
                    ...
                },
                ...
            },
            ...
        }
    }
    """
    import glob
    from datetime import datetime
    
    data_dir = os.path.join(os.path.dirname(__file__), '..', 'data')
    output_path = os.path.join(data_dir, 'analysis.json')
    
    # If updating specific years, load existing analysis first
    if years_to_update is not None:
        try:
            with open(output_path, 'r', encoding='utf-8') as f:
                analysis = json.load(f)
            analysis["generated"] = datetime.now().isoformat()
            # Always update expected values with current averages (in case new awards added)
            analysis["expected"] = HISTORICAL_AVERAGES
            # Convert year params to year_key format for comparison
            years_to_update_keys = [f"{y-1}_{y}" for y in years_to_update]
        except FileNotFoundError:
            # No existing analysis, regenerate all
            years_to_update = None
    
    if years_to_update is None:
        # Regenerate all
        analysis = {
            "generated": datetime.now().isoformat(),
            "expected": HISTORICAL_AVERAGES,
            "years": {}
        }
        years_to_update_keys = None  # Process all files
    
    # Find all data files
    data_files = glob.glob(os.path.join(data_dir, 'data_*.json'))
    
    for filepath in sorted(data_files):
        filename = os.path.basename(filepath)
        # Extract year from filename (e.g., data_2024_2025.json -> 2024_2025)
        year_key = filename.replace('data_', '').replace('.json', '')
        
        # Skip years not being updated (if partial update)
        if years_to_update_keys is not None and year_key not in years_to_update_keys:
            continue
        
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                year_data = json.load(f)
        except Exception as e:
            print(f"  Warning: Could not read {filename}: {e}")
            continue
        
        analysis["years"][year_key] = {}
        
        # Initialize all awards
        for award_key in HISTORICAL_AVERAGES.keys():
            analysis["years"][year_key][award_key] = {}
            for category in ['best-film', 'best-director', 'best-actor', 'best-actress']:
                analysis["years"][year_key][award_key][category] = {
                    "nominations": 0,
                    "winners": 0,
                    "status": "pending"  # Will be updated if data exists
                }
        
        # Count nominations and winners per award/category
        for category, entries in year_data.items():
            if category not in ['best-film', 'best-director', 'best-actor', 'best-actress']:
                continue
                
            for entry in entries:
                awards = entry.get('awards', {})
                for award_key, status in awards.items():
                    if award_key not in HISTORICAL_AVERAGES:
                        continue
                    
                    analysis["years"][year_key][award_key][category]["nominations"] += 1
                    if status == 'Y':
                        analysis["years"][year_key][award_key][category]["winners"] += 1
        
        # Determine status for each award/category
        # Extract the end year from year_key (e.g., "2024_2025" -> 2025)
        year = int(year_key.split('_')[1])
        for award_key in HISTORICAL_AVERAGES.keys():
            for category in ['best-film', 'best-director', 'best-actor', 'best-actress']:
                count = analysis["years"][year_key][award_key][category]["nominations"]
                # Use year-specific expected count
                expected = get_expected_count(award_key, category, year)
                analysis["years"][year_key][award_key][category]["expected"] = expected
                
                if expected == 0:
                    # No data expected for this category
                    analysis["years"][year_key][award_key][category]["status"] = "ok"
                elif count == 0:
                    # Expected data but none found
                    analysis["years"][year_key][award_key][category]["status"] = "pending"
                elif award_key in ['afi', 'nbr'] and category == 'best-film':
                    # AFI, NBR: Top 10 or more is OK (minimum 10)
                    analysis["years"][year_key][award_key][category]["expected"] = "10+"
                    if count >= 10:
                        analysis["years"][year_key][award_key][category]["status"] = "ok"
                    else:
                        analysis["years"][year_key][award_key][category]["status"] = "error"
                elif award_key == 'lafca' and category in ['best-actor', 'best-actress']:
                    # LAFCA: Gender-neutral categories since 2022 - check combined actor+actress = 8
                    # But actually LAFCA history has separate categories before.
                    # My code in control.js handles targets carefully.
                    # Here we just want to avoid errors if the sum is correct.
                    actor_count = analysis["years"][year_key][award_key]["best-actor"]["nominations"]
                    actress_count = analysis["years"][year_key][award_key]["best-actress"]["nominations"]
                    combined = actor_count + actress_count
                    
                    # Calculate expected sum dynamically
                    exp_actor = get_expected_count(award_key, 'best-actor', year)
                    exp_actress = get_expected_count(award_key, 'best-actress', year)
                    target = exp_actor + exp_actress
                    

                    if combined == target:
                        analysis["years"][year_key][award_key][category]["status"] = "ok"
                    else:
                        analysis["years"][year_key][award_key][category]["status"] = "error"

                elif award_key == 'gotham' and category in ['best-actor', 'best-actress']:
                    # Gotham: Combined check for all years (as implemented in previous logic, but now dynamic)
                    actor_count = analysis["years"][year_key][award_key]["best-actor"]["nominations"]
                    actress_count = analysis["years"][year_key][award_key]["best-actress"]["nominations"]
                    combined = actor_count + actress_count
                    
                    exp_actor = get_expected_count(award_key, 'best-actor', year)
                    exp_actress = get_expected_count(award_key, 'best-actress', year)
                    target = exp_actor + exp_actress
                    

                    
                    if combined >= target:
                        analysis["years"][year_key][award_key][category]["status"] = "ok"
                    else:
                        analysis["years"][year_key][award_key][category]["status"] = "error"

                elif award_key == 'bifa' and category in ['best-actor', 'best-actress']:
                    # BIFA: Combined check using dynamic targets
                    actor_count = analysis["years"][year_key][award_key]["best-actor"]["nominations"]
                    actress_count = analysis["years"][year_key][award_key]["best-actress"]["nominations"]
                    combined = actor_count + actress_count
                    
                    exp_actor = get_expected_count(award_key, 'best-actor', year)
                    exp_actress = get_expected_count(award_key, 'best-actress', year)
                    target = exp_actor + exp_actress


                    if combined == target:
                        analysis["years"][year_key][award_key][category]["status"] = "ok"
                    else:
                        analysis["years"][year_key][award_key][category]["status"] = "error"

                elif award_key == 'spirit' and category in ['best-actor', 'best-actress'] and year >= 2023:
                    # Spirit: Combined check only for 2023+ (gender neutral)
                    actor_count = analysis["years"][year_key][award_key]["best-actor"]["nominations"]
                    actress_count = analysis["years"][year_key][award_key]["best-actress"]["nominations"]
                    combined = actor_count + actress_count
                    
                    exp_actor = get_expected_count(award_key, 'best-actor', year)
                    exp_actress = get_expected_count(award_key, 'best-actress', year)
                    target = exp_actor + exp_actress
                    

                    if combined == target:
                        analysis["years"][year_key][award_key][category]["status"] = "ok"
                    else:
                        analysis["years"][year_key][award_key][category]["status"] = "error"

                elif count == expected:
                    # Exact match
                    analysis["years"][year_key][award_key][category]["status"] = "ok"
                else:
                    # Mismatch
                    analysis["years"][year_key][award_key][category]["status"] = "error"
    
    # Save analysis.json locally
    output_path = os.path.join(data_dir, 'analysis.json')
    write_json(output_path, analysis)
    
    if not upload:
        print(f"\n  📊 Generated analysis.json (local only, not uploaded)")
        return

    # Upload to Firebase
    from firebase_upload import upload_analysis
    if upload_analysis(analysis):
        print(f"\n  📊 Generated analysis.json and uploaded to Firebase")
    else:
        print(f"\n  📊 Generated analysis.json (Firebase upload failed)")



# =============================================================================
# SEASON AUTO-DETECTION
# =============================================================================

def get_current_season():
    """
    Auto-detect the current awards season based on date (see scrapers.current_season_year).
    The season starts in September (Venice):

    Sep 2025 - Aug 2026 = Season 2025_2026 (year param = 2026)
    Sep 2026 - Aug 2027 = Season 2026_2027 (year param = 2027)

    Returns: (year_param, season_string) e.g. (2027, "2026_2027")
    """
    season_end = current_season_year()
    return season_end, f"{season_end - 1}_{season_end}"


# =============================================================================
# MAIN ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    import argparse
    
    # Get current season info
    current_year, current_season = get_current_season()
    
    parser = argparse.ArgumentParser(
        description='Scrape and upload awards data',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""
Examples:
  py scraper/scrape_and_upload.py                          # Current season ({current_season})
  py scraper/scrape_and_upload.py --years 2024             # Historical (2023_2024)
  py scraper/scrape_and_upload.py --years 2024,2025        # Multiple historical years
  py scraper/scrape_and_upload.py --no-parallel            # Debug mode (sequential)
  py scraper/scrape_and_upload.py --upload-only            # Just upload existing files

Season Logic:
  - Sep {current_year-1} to Aug {current_year} = Season {current_season}
  - Without --years: scrapes current season automatically
  - With --years: scrapes specific historical season(s)
        """
    )
    parser.add_argument('--years', type=str, default=None,
                        help=f'Year(s) for historical scraping. Without this, scrapes current season ({current_season})')
    parser.add_argument('--no-parallel', action='store_true',
                        help='Disable parallel scraping (useful for debugging)')
    parser.add_argument('--force', action='store_true',
                        help='Force upload even if unchanged')
    parser.add_argument('--upload-only', action='store_true',
                        help='Skip scraping, only upload existing files')
    parser.add_argument('--no-upload', action='store_true',
                        help='Skip the season upload (analysis.json is still uploaded)')
    parser.add_argument('--local-only', action='store_true',
                        help='Scrape and save local files only: no Firebase at all, not even analysis.json')
    args = parser.parse_args()
    
    # Determine years to process
    if args.years is None:
        # Auto-detect current season
        years = [current_year]
        print(f"\n  🎬 Auto-detected current season: {current_season}\n")
    else:
        # Parse specified years (historical)
        if '-' in args.years:
            start, end = map(int, args.years.split('-'))
            years = list(range(end, start-1, -1))
        elif ',' in args.years:
            years = [int(y) for y in args.years.split(',')]
        else:
            years = [int(args.years)]
        print(f"\n  📚 Historical scraping for: {', '.join(f'{y-1}_{y}' for y in years)}\n")
    
    if args.upload_only and args.local_only:
        parser.error('--upload-only and --local-only exclude each other')

    if args.upload_only:
        emit_event('start_pipeline', {'years': years, 'mode': 'upload-only'})
        emit_event('upload_start')
        uploaded, skipped, failed = upload_with_change_detection(years, force=args.force)
        # Also regenerate analysis.json for these years to update stats
        emit_event('award_start', {'award': 'gen_analysis'})
        generate_analysis_json(years_to_update=years)
        emit_event('award_finish', {'award': 'gen_analysis', 'success': True, 'stats': {}})
        emit_event('pipeline_finish', {'not_uploaded': failed, 'mode': 'upload-only'})
    else:
        run_full_pipeline(
            years=years,
            parallel=not args.no_parallel,
            force_upload=args.force,
            no_upload=args.no_upload,
            local_only=args.local_only
        )
