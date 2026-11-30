# -*- coding: utf-8 -*-
"""
VENICE Awards Scraper
"""

import re
from urllib.parse import quote, unquote

import requests
from bs4 import BeautifulSoup

from . import CEREMONY_MAP, URL_TEMPLATES, HTTP_HEADERS, fetch_page, ordinal, init_results

IT_WIKI = 'https://it.wikipedia.org/wiki/'


def _title_from_url(url):
    return unquote(url.rsplit('/wiki/', 1)[-1]).replace('_', ' ')


def english_title(it_title):
    """English Wikipedia title for an Italian Wikipedia article, read from the article
    page itself (its language links), without the disambiguation suffix:
    "Il segreto di Vera Drake" -> "Vera Drake". None if there is no English article,
    if the Italian title is a redirect to another article ("Benny Safdie" -> the Safdie
    brothers) or if the request fails. Plain page loads, not the API: the API throttles
    anonymous clients after a few dozen calls."""
    url = IT_WIKI + quote(it_title.replace(' ', '_'), safe="()'!,")
    try:
        response = requests.get(url, headers=HTTP_HEADERS, timeout=15)
    except Exception:
        return None
    if response.status_code != 200:
        return None
    soup = BeautifulSoup(response.text, 'html.parser')
    canonical = soup.find('link', rel='canonical')
    if canonical and canonical.get('href'):
        if _title_from_url(canonical['href']).lower() != it_title.replace('_', ' ').lower():
            return None
    link = soup.find('a', attrs={'hreflang': 'en'})
    if not link or not link.get('href'):
        return None
    return re.sub(r'\s*\([^)]*\)$', '', _title_from_url(link['href'])).strip() or None


_LEADING_A = re.compile(r"^(?:a|ad)\s+(?=[A-ZÀ-ÖØ-Þ0-9])")   # "a The Wrestler", "a Shirin Neshat"
_TRAILING_PAREN = re.compile(r"\s*\([^)]*\)\s*$")              # "Brian de Palma (USA)"
_REF = re.compile(r"\[[^\]]*\]")


def _own_tags(li, name):
    """Tags of a list item outside its nested lists."""
    out = []
    for node in li.children:
        if getattr(node, 'name', None) in ('ul', 'ol'):
            continue
        if getattr(node, 'name', None) == name:
            out.append(node)
        elif hasattr(node, 'find_all'):
            out.extend(node.find_all(name))
    return out


def _clean(text):
    return ' '.join(_REF.sub('', text or '').split()).strip(' ,;:')


def fix_from_markup(li, entry, cat):
    """Italian Wikipedia marks the winning title in italics and the person in bold.
    Reading them from the markup avoids the regex debris: "a The Wrestler",
    "Il segreto" (cut at "di" in "Il segreto di Vera Drake"), "Il clan ( El Clan ) (Argentina)"."""
    italics = [_clean(i.get_text(' ', strip=True)) for i in _own_tags(li, 'i')]
    italics = [t for t in italics if t]
    bolds = [b for b in _own_tags(li, 'b') if not b.find_parent('i')]
    bolds = [_clean(b.get_text(' ', strip=True)) for b in bolds]
    bolds = [t for t in bolds if t and 'leone' not in t.lower() and 'coppa' not in t.lower()]
    if cat == 'best-film':
        if italics:
            entry['name'] = italics[0]
    else:
        # Each person takes the first title after their own name: one item can hold two
        # winners ("Amat Escalante per La región salvaje e Andrei Konchalovsky per Paradise")
        film_after = None
        seen_name = False
        for node in li.descendants:
            if getattr(node, 'name', None) in ('ul', 'ol'):
                break
            if getattr(node, 'name', None) == 'b' and not node.find_parent('i'):
                text = _clean(node.get_text(' ', strip=True))
                seen_name = bool(text) and (text in entry['name'] or entry['name'] in text)
            elif seen_name and getattr(node, 'name', None) == 'i':
                film_after = _clean(node.get_text(' ', strip=True)) or None
                break
        if entry.get('film') and (film_after or italics):
            entry['film'] = film_after or italics[0]
        for b in bolds:
            if b in entry['name'] or entry['name'] in b:
                entry['name'] = b
                break
    entry['name'] = _LEADING_A.sub('', _clean(entry['name']))
    if cat != 'best-film':
        entry['name'] = _TRAILING_PAREN.sub('', entry['name'])
    if entry.get('film'):
        entry['film'] = _LEADING_A.sub('', _clean(entry['film']))

def use_english_names(soup, results):
    """Italian Wikipedia transliterates names ("Il'ja Chržanovskij" for Ilya Khrzhanovsky).
    The other awards come from English Wikipedia, so a linked winner takes the title of the
    English article about the same person; rows then merge and TMDB finds the photo.
    Film titles are left alone: English article titles can differ from the festival
    listing ("DAU" vs "Dau")."""
    linked = {}
    for a in soup.find_all('a', title=True):
        text = a.get_text(strip=True)
        if text and text not in linked:
            linked[text] = a['title']
    cache = {}

    def english(name, person=True):
        title = linked.get(name)
        if not title:
            return name
        if title not in cache:
            cache[title] = english_title(title)
        new = cache[title]
        if not new or new.lower() == name.lower():
            return name  # no English article, or only the capitalisation differs ("DAU"/"Dau")
        # Same person, different spelling: a different word count means another article
        if not person or len(new.split()) == len(name.split()):
            print(f"    Venice: '{name}' -> '{new}' (English Wikipedia)")
            return new
        return name

    for entry in results.get('best-film', []):
        entry['name'] = english(entry['name'], person=False)
    for cat in ('best-director', 'best-actor', 'best-actress'):
        for entry in results.get(cat, []):
            entry['name'] = english(entry['name'])
            if entry.get('film'):
                entry['film'] = english(entry['film'], person=False)
    return results


def scrape_venice(ceremony_num):
    """
    Scrape Venice Film Festival (Mostra di Venezia) from Italian Wikipedia.
    Extracts from 'Premi della selezione ufficiale' > 'Concorso' section:
    - Leone d'oro (best film)
    - Leone d'argento - regia (best director)
    - Coppa Volpi maschile (best actor)
    - Coppa Volpi femminile (best actress)
    """
    url = URL_TEMPLATES['venice'].format(ord=ceremony_num)
    print(f"  VENICE ({ceremony_num}th): {url}")
    
    soup = fetch_page(url)
    if not soup:
        return {}
    
    results = {
        'best-film': [],
        'best-director': [],
        'best-actor': [],
        'best-actress': []
    }
    
    # Find Awards Section
    # Strategy:
    # 1. Look for specific H3 "Premi della selezione ufficiale" (standard modern)
    # 2. Look for H3 "Premi principali" (some years like 2011)
    # 3. Look for H2 "Premi" or "Giuria e Premi" and parse children (older years)
    
    premi_section = None
    
    # 1. Try specific H3 IDs/Text
    candidates_h3 = [
        'Premi_della_selezione_ufficiale',
        'Premi_ufficiali',
        'Premi_principali',
        'Concorso'
    ]
    
    for c_id in candidates_h3:
        premi_section = soup.find('h3', id=c_id)
        if premi_section: break
        
    if not premi_section:
        # Fallback: search by text
        for h3 in soup.find_all('h3'):
            text = h3.get_text().lower()
            if ('premi' in text and ('selezione' in text or 'ufficiali' in text or 'principali' in text)) or \
               ('leone' in text and "d'oro" in text):
                premi_section = h3
                break

    # 2. If not found, look for H2 "Premi" or "Giuria e premi"
    start_from_h2 = False
    if not premi_section:
        for h2 in soup.find_all('h2'):
            text = h2.get_text().lower()
            if text in ['premi', 'giuria e premi', 'premi ufficiali', 'i premi']:
                premi_section = h2
                start_from_h2 = True
                break
                
    if not premi_section:
        print(f"    Venice: Awards section header not found")
        return results

    import re

    # Helper function to parse awards from li items
    def parse_venice_li(li, results, forced_category=None):
        before = {cat: len(v) for cat, v in results.items()}
        _parse_venice_li(li, results, forced_category)
        for cat, entries in results.items():
            for entry in entries[before[cat]:]:
                if not entry.get('_from_markup'):
                    fix_from_markup(li, entry, cat)
                    entry['_from_markup'] = True

    def _parse_venice_li(li, results, forced_category=None):
        nested_ul = li.find('ul')
        text = li.get_text(" ", strip=True)
        # Remove nested UL text if present to process the main line
        if nested_ul:
            ul_text = nested_ul.get_text(" ", strip=True)
            if text.endswith(ul_text):
                text = text[:-len(ul_text)].strip()
        
        text_lower = text.lower()
        
        # --- PATTERN MATCHING ---
        
        # 1. EXCLUSIONS for special awards
        # "Leone d'oro alla carriera", "Leone d'oro speciale", "Gran Premio della Giuria" are NOT the main prizes we track.
        # Exception: "Premio speciale per la regia" IS a director award we WANT.
        if "carriera" in text_lower or "ensemble" in text_lower or "dell'opera" in text_lower:
            return
        
        # Skip "speciale" UNLESS it's specifically for "regia"
        if "speciale" in text_lower and "regia" not in text_lower:
            return
            
        # Skip Grand Jury Prize (not the main film winner, not a director award)
        if "gran premio" in text_lower:
            return
            
        # EXCLUDE "Cinema del presente" section awards (non-main competition)
        if "cinema del presente" in text_lower or "presente" in text_lower:
            return

        is_best_film = ("leone d'oro" in text_lower and "miglior film" in text_lower)
        if not is_best_film and forced_category == 'best-film':
            is_best_film = "miglior film" in text_lower or (":" in text and "leone" not in text_lower) # Simple line in nested category
            
        if is_best_film:
            # Try regex: "Leone d'oro...: [Film] di [Director]"
            # Or just ": [Film] di [Director]" if context is known
            match = re.search(r":\s*(.+?)\s+di\s+", text, re.IGNORECASE)
            if match:
                film = match.group(1).strip()
                # Clean up ", regia" suffix if present (e.g. "The Room Next Door, regia")
                film = re.sub(r',?\s*regia$', '', film, flags=re.IGNORECASE).strip()
                
                # Remove italics or quotes if present (simple cleanup)
                results['best-film'].append({
                    'name': film,
                    'awards': {'venice': 'Y'}
                })
                # If we found it, return to avoid double adding
                return

        # 2. Coppa Volpi (Actor/Actress)
        # Formats: "Coppa Volpi per la miglior interpretazione maschile/femminile: [Name] per [Film]"
        #          "Coppa Volpi al miglior attore/attrice: [Name] per [Film]"
        key = None
        if "coppa volpi" in text_lower:
            if "maschile" in text_lower or "attore" in text_lower: key = 'best-actor'
            elif "femminile" in text_lower or "attrice" in text_lower: key = 'best-actress'
        elif forced_category in ['best-actor', 'best-actress']:
            key = forced_category
            
        if key:
            # Regex: "...: [Name] per [Film]"
            match = re.search(r":\s*(.+?)\s+per\s+(.+)", text, re.IGNORECASE)
            if match:
                person_text = match.group(1).strip()
                film = match.group(2).strip()
                # Clean up film (remove parentheses like "(Tao Jie)")
                film = re.sub(r'\s*\(.*?\)$', '', film)
                
                # Handle co-winners: split on " e " or " and " (Italian and English)
                # Pattern: "Name1 e Name2" or "Name1, Name2 e Name3"
                persons = []
                if ' e ' in person_text.lower():
                    # Split on " e " (case insensitive)
                    parts = re.split(r'\s+e\s+', person_text, flags=re.IGNORECASE)
                    for part in parts:
                        # Further split on comma for format "Name1, Name2 e Name3"
                        sub_parts = [p.strip() for p in part.split(',') if p.strip()]
                        persons.extend(sub_parts)
                elif ' and ' in person_text.lower():
                    parts = re.split(r'\s+and\s+', person_text, flags=re.IGNORECASE)
                    for part in parts:
                        sub_parts = [p.strip() for p in part.split(',') if p.strip()]
                        persons.extend(sub_parts)
                else:
                    persons = [person_text]
                
                # Add each person as a separate entry
                for person in persons:
                    if person:  # Skip empty strings
                        results[key].append({
                            'name': person,
                            'film': film,
                            'awards': {'venice': 'Y'}
                        })
                return

        # 3. Best Director (Leone d'argento)
        # Formats: "Leone d'argento...regia...: [Film] di [Director]"
        #          "Premio speciale per la regia: [Film] di [Director]"
        #          "Premio per la migliore regia: [Film] di [Director]"
        is_director = False
        if ("leone d'argento" in text_lower and "regia" in text_lower): 
            # Exclude Grand Jury Prize (Leone d'argento - Gran premio della giuria)
            # which might contain "regia di" in the description but is NOT the Director award.
            if "gran premio" not in text_lower:
                is_director = True
        elif "premio speciale per la regia" in text_lower: is_director = True
        elif "premio per la migliore regia" in text_lower: is_director = True
        elif forced_category == 'best-director': is_director = True
        
        if is_director:
             # Pattern A: "...: [Director] per [Film]" (e.g. Leone d'Argento a X per Y)
            # First check for Double Winner (e.g. 2016: "Name1 per Film1 e Name2 per Film2")
            match_double = re.search(r":\s*(.+?)\s+per\s+(.+?)\s+(?:e|and)\s+(.+?)\s+per\s+(.+)", text, re.IGNORECASE)
            if match_double:
                dir1 = match_double.group(1).strip()
                film1 = match_double.group(2).strip()
                dir2 = match_double.group(3).strip()
                film2 = match_double.group(4).strip()
                
                # Cleanup films (remove parens like "(ex aequo)")
                film1 = re.sub(r'\s*\(.*?\)$', '', film1)
                film2 = re.sub(r'\s*\(.*?\)$', '', film2)
                
                results['best-director'].append({'name': dir1, 'film': film1, 'awards': {'venice': 'Y'}})
                results['best-director'].append({'name': dir2, 'film': film2, 'awards': {'venice': 'Y'}})
                return

            match = re.search(r":\s*(.+?)\s+per\s+(.+)", text, re.IGNORECASE)
            if match:
                person = match.group(1).strip()
                film = match.group(2).strip()
                results['best-director'].append({
                    'name': person,
                    'film': film,
                    'awards': {'venice': 'Y'}
                })
                return
            
            # Pattern B: "...: [Film] di [Director]" (e.g. Premio speciale: Film di Director)
            match_di = re.search(r":\s*(.+?)\s+di\s+(.+)", text, re.IGNORECASE)
            if match_di:
                film = match_di.group(1).strip()
                # Clean up ", regia" suffix if present
                film = re.sub(r',?\s*regia$', '', film, flags=re.IGNORECASE).strip()
                
                person = match_di.group(2).strip()
                results['best-director'].append({
                    'name': person,
                    'film': film,
                    'awards': {'venice': 'Y'}
                })
                return

        # --- FALLBACK / ORIGINAL LOGIC (for other years/formats) ---
        
        # Determine if parent defines a category
        category = forced_category
        
        if not category:
            if "leone d'oro" in text_lower: category = 'best-film'
            elif "leone d'argento" in text_lower and 'regia' in text_lower and "gran premio" not in text_lower: category = 'best-director'
            elif 'coppa volpi' in text_lower and 'maschile' in text_lower: category = 'best-actor'
            elif 'coppa volpi' in text_lower and 'femminile' in text_lower: category = 'best-actress'
            elif 'miglior attore' in text_lower: category = 'best-actor'
            elif 'miglior attrice' in text_lower: category = 'best-actress'
            elif 'miglior film' in text_lower: category = 'best-film'
            elif 'miglior regia' in text_lower: category = 'best-director'

        # If li has nested ul, process children with found category
        if nested_ul:
            nested_lis = nested_ul.find_all('li', recursive=False)
            for nested_li in nested_lis:
                parse_venice_li(nested_li, results, forced_category=category)
            return
        
        if not category:
            return

        # Extract winners
        # Cases:
        # A. <b>Winner Name</b> ... <i>Film</i>
        # B. <b>Winner Name</b> (Film)
        # C. <i>Film</i> di <b>Director</b> (Best Film case)
        # D. Leone d'oro al miglior film: <i>Film</i> di <b>Director</b> (Flat list)
        
        b_tags = li.find_all('b')
        i_tags = li.find_all('i')
        a_tags = li.find_all('a')
        
        if category == 'best-film':
            # Priority: <i> tag often holds film title
            film_name = None
            if i_tags:
                film_name = i_tags[0].get_text().strip()
            elif b_tags: 
                # Sometimes film is bold if no director mentioned or different style
                # But check if bold is "Leone d'oro" (the category)
                possible_film = b_tags[0].get_text().strip()
                if "leone" not in possible_film.lower() and "miglior" not in possible_film.lower():
                     film_name = possible_film
            elif a_tags:
                 # Check links, excluding category links
                 for a in a_tags:
                     txt = a.get_text().strip()
                     if "leone" not in txt.lower():
                         film_name = txt
                         break
            
            if film_name and len(film_name) >= 2:
                # Dedupe
                if not any(e['name'] == film_name for e in results['best-film']):
                    results['best-film'].append({
                        'name': film_name,
                        'awards': {'venice': 'Y'}
                    })
                
        elif category in ['best-director', 'best-actor', 'best-actress']:
            # Person Categories
            accepted_entries = []
            
            if b_tags:
                for b in b_tags:
                    name = b.get_text().strip()
                    # Filter out category names in bold (e.g. <b>Coppa Volpi:</b> Name)
                    if "coppa" in name.lower() or "miglior" in name.lower():
                        continue
                    accepted_entries.append({'name': name})
            elif a_tags:
                # If no bold, try links (common in old wikis)
                # But careful not to pick film link
                # Structure: Name (Film) or Name - Film
                # Heuristic: Person often first link, or link before italic film
                pass # Relying on bold for now is safer, most wikis use bold for winners.
                     # If needed, can expand.
            
            # Associate films
            if accepted_entries:
                film_title = None
                if i_tags:
                    film_title = i_tags[0].get_text().strip()
                
                for entry in accepted_entries:
                    entry['awards'] = {'venice': 'Y'}
                    if film_title:
                        entry['film'] = film_title
                    results[category].append(entry)

    # Navigation Logic
    container = premi_section.parent
    
    # If we started from a div wrapper (mw-heading)
    if container.name == 'div' and 'mw-heading' in container.get('class', []):
        current = container.next_sibling
    else:
        current = premi_section.next_sibling
        
    found_awards = False
    
    while current:
        if not current.name:
            current = current.next_sibling
            continue
        
        # Stop conditions
        if start_from_h2:
             # Stop at next H2
             if current.name == 'h2': break
             if current.name == 'div' and 'mw-heading' in str(current.get('class', [])):
                 h2_next = current.find('h2')
                 if h2_next: break
        else:
             # Started from H3
             if current.name in ['h2', 'h3']: break
             if current.name == 'div' and 'mw-heading' in str(current.get('class', [])):
                 break

        # Process Content
        if current.name == 'ul':
            print(f"    Found UL, parsing items...")
            for li in current.find_all('li', recursive=False):
                parse_venice_li(li, results)
            found_awards = True
            
        # NEW FORMAT: Look for section containing 'Concorso'
        if current.name == 'section':
            section_text = current.get_text().lower()
            if 'concorso' in section_text or 'ufficiali' in section_text:
                 # Parse ULs inside this section
                 for ul in current.find_all('ul'):
                     for li in ul.find_all('li', recursive=False):
                         parse_venice_li(li, results)
                 found_awards = True
            else:
                 pass # Not a relevant section, maybe collision or other awards
        # In some years (2011), H3 "Premi principali" is nested under H2 "Premi"
        # If we started from H2, we might encounter H3s.
        if start_from_h2 and current.name == 'h3':
             text = current.get_text().lower()
             if 'principali' in text or 'ufficiali' in text or 'concorso' in text:
                 # This is a good section, continue processing its siblings?
                 # Actually, usually the UL is immediately after this H3.
                 # Let the loop continue, next iteration will find UL.
                 pass
             else:
                 # Collateral awards or others -> maybe skip ULs?
                 # But sticking to "parse everything under H2" usually works because
                 # parse_venice_li filters by keyword (Leone d'oro etc).
                 pass

        current = current.next_sibling
    
    for entries in results.values():
        for entry in entries:
            entry.pop('_from_markup', None)
    use_english_names(soup, results)

    total = sum(len(v) for v in results.values())
    print(f"    Venice {ceremony_num}: Found {total} entries (Films: {len(results['best-film'])}, Dir: {len(results['best-director'])}, Actor: {len(results['best-actor'])}, Actress: {len(results['best-actress'])})")
    return results


