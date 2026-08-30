"""
Dota Carry Picker -- standalone desktop app.

Two files, no server:
  carrypicker.py   -- this file: UI, Dotabuff fetching, recommendations
  screen_reader.py -- reads enemy picks off the hero-select screen
  heroes.json      -- matchup data + favourites (created automatically)

Run:  python carrypicker.py
"""

import json
import os
import re
import sys
import threading
import time
import queue

import requests
from bs4 import BeautifulSoup

import screen_reader
from screen_reader import ALL_HEROES


# ── Paths (script or PyInstaller exe) ────────────────────────
def app_dir():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


HEROES_FILE = os.path.join(app_dir(), 'heroes.json')


def dota_running():
    """True if the Dota 2 process exists. Non-Windows: always True."""
    if sys.platform != 'win32':
        return True
    try:
        import subprocess
        out = subprocess.run(
            ['tasklist', '/FI', 'IMAGENAME eq dota2.exe', '/NH'],
            capture_output=True, text=True, timeout=5,
            creationflags=0x08000000)          # CREATE_NO_WINDOW
        return 'dota2.exe' in out.stdout.lower()
    except Exception:
        return True                            # fail open


# ── Most-played role per hero (used for the filter tabs) ─────
ROLE_ORDER = ['Carry', 'Mid', 'Offlane', 'Support']
HERO_ROLES = {
    'Abaddon': 'Support', 'Alchemist': 'Carry', 'Ancient Apparition': 'Support',
    'Anti-Mage': 'Carry', 'Arc Warden': 'Carry', 'Axe': 'Offlane',
    'Bane': 'Support', 'Batrider': 'Offlane', 'Beastmaster': 'Offlane',
    'Bloodseeker': 'Carry', 'Bounty Hunter': 'Support', 'Brewmaster': 'Offlane',
    'Bristleback': 'Offlane', 'Broodmother': 'Offlane',
    'Centaur Warrunner': 'Offlane', 'Chaos Knight': 'Carry', 'Chen': 'Support',
    'Clinkz': 'Carry', 'Clockwerk': 'Support', 'Crystal Maiden': 'Support',
    'Dark Seer': 'Offlane', 'Dark Willow': 'Support', 'Dawnbreaker': 'Offlane',
    'Dazzle': 'Support', 'Death Prophet': 'Mid', 'Disruptor': 'Support',
    'Doom': 'Offlane', 'Dragon Knight': 'Mid', 'Drow Ranger': 'Carry',
    'Earth Spirit': 'Support', 'Earthshaker': 'Support', 'Elder Titan': 'Support',
    'Ember Spirit': 'Mid', 'Enchantress': 'Support', 'Enigma': 'Support',
    'Faceless Void': 'Carry', 'Grimstroke': 'Support', 'Gyrocopter': 'Carry',
    'Hoodwink': 'Support', 'Huskar': 'Mid', 'Invoker': 'Mid', 'Io': 'Support',
    'Jakiro': 'Support', 'Juggernaut': 'Carry', 'Keeper of the Light': 'Support',
    'Kez': 'Carry', 'Kunkka': 'Mid', 'Legion Commander': 'Offlane',
    'Leshrac': 'Mid', 'Lich': 'Support', 'Lifestealer': 'Carry', 'Lina': 'Mid',
    'Lion': 'Support', 'Lone Druid': 'Carry', 'Luna': 'Carry', 'Lycan': 'Offlane',
    'Magnus': 'Offlane', 'Marci': 'Support', 'Mars': 'Offlane', 'Medusa': 'Carry',
    'Meepo': 'Mid', 'Mirana': 'Support', 'Monkey King': 'Carry',
    'Morphling': 'Carry', 'Muerta': 'Carry', 'Naga Siren': 'Carry',
    "Nature's Prophet": 'Offlane', 'Necrophos': 'Offlane',
    'Night Stalker': 'Offlane', 'Nyx Assassin': 'Support', 'Ogre Magi': 'Support',
    'Omniknight': 'Support', 'Oracle': 'Support', 'Outworld Destroyer': 'Mid',
    'Pangolier': 'Offlane', 'Phantom Assassin': 'Carry',
    'Phantom Lancer': 'Carry', 'Phoenix': 'Support', 'Primal Beast': 'Offlane',
    'Puck': 'Mid', 'Pudge': 'Support', 'Pugna': 'Support',
    'Queen of Pain': 'Mid', 'Razor': 'Mid', 'Riki': 'Carry',
    'Ringmaster': 'Support', 'Rubick': 'Support', 'Sand King': 'Offlane',
    'Shadow Demon': 'Support', 'Shadow Fiend': 'Mid', 'Shadow Shaman': 'Support',
    'Silencer': 'Support', 'Skywrath Mage': 'Support', 'Slardar': 'Offlane',
    'Slark': 'Carry', 'Snapfire': 'Support', 'Sniper': 'Carry',
    'Spectre': 'Carry', 'Spirit Breaker': 'Support', 'Storm Spirit': 'Mid',
    'Sven': 'Carry', 'Techies': 'Support', 'Templar Assassin': 'Mid',
    'Terrorblade': 'Carry', 'Tidehunter': 'Offlane', 'Timbersaw': 'Offlane',
    'Tinker': 'Mid', 'Tiny': 'Mid', 'Treant Protector': 'Support',
    'Troll Warlord': 'Carry', 'Tusk': 'Support', 'Underlord': 'Offlane',
    'Undying': 'Support', 'Ursa': 'Carry', 'Vengeful Spirit': 'Support',
    'Venomancer': 'Support', 'Viper': 'Offlane', 'Visage': 'Support',
    'Void Spirit': 'Mid', 'Warlock': 'Support', 'Weaver': 'Carry',
    'Windranger': 'Mid', 'Winter Wyvern': 'Support', 'Witch Doctor': 'Support',
    'Wraith King': 'Carry', 'Zeus': 'Mid',
}


# ── Hero name shorthands ─────────────────────────────────────
CURATED_ALIASES = {
    'am': 'Anti-Mage', 'pa': 'Phantom Assassin', 'pl': 'Phantom Lancer',
    'ta': 'Templar Assassin', 'sf': 'Shadow Fiend', 'wk': 'Wraith King',
    'sk': 'Sand King', 'ck': 'Chaos Knight', 'dk': 'Dragon Knight',
    'lc': 'Legion Commander', 'mk': 'Monkey King', 'od': 'Outworld Destroyer',
    'qop': 'Queen of Pain', 'np': "Nature's Prophet", 'furion': "Nature's Prophet",
    'kotl': 'Keeper of the Light', 'cm': 'Crystal Maiden', 'wr': 'Windranger',
    'ww': 'Winter Wyvern', 'wd': 'Witch Doctor', 'sd': 'Shadow Demon',
    'sb': 'Spirit Breaker', 'bara': 'Spirit Breaker', 'ns': 'Night Stalker',
    'bh': 'Bounty Hunter', 'aa': 'Ancient Apparition', 'dp': 'Death Prophet',
    'tb': 'Terrorblade', 'et': 'Elder Titan', 'ld': 'Lone Druid',
    'ls': 'Lifestealer', 'naix': 'Lifestealer', 'es': 'Earthshaker',
    'void': 'Faceless Void', 'potm': 'Mirana', 'wisp': 'Io',
    'necro': 'Necrophos', 'dusa': 'Medusa', 'cent': 'Centaur Warrunner',
    'venge': 'Vengeful Spirit', 'timber': 'Timbersaw', 'ogre': 'Ogre Magi',
    'sky': 'Skywrath Mage', 'troll': 'Troll Warlord',
    'treant': 'Treant Protector', 'brood': 'Broodmother',
}


def _norm(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())


def _build_aliases():
    amap = {}
    collided = set()
    for h in ALL_HEROES:                       # auto acronyms: Storm Spirit -> ss
        words = re.split(r'[\s-]+', h.lower())
        if len(words) < 2:
            continue
        ac = ''.join(w[0] for w in words if w)
        if ac in amap and amap[ac] != h:
            collided.add(ac)
        else:
            amap[ac] = h
    for c in collided:                          # drop ambiguous (ss, es...)
        amap.pop(c, None)
    amap.update(CURATED_ALIASES)                # curated picks win
    return amap


ALIASES = _build_aliases()


def canonical_hero(text):
    """Expand shorthand ('mk') / fix caps to the proper hero name, or None."""
    raw = (text or '').strip().lower()
    if not raw:
        return None
    if raw in ALIASES:
        return ALIASES[raw]
    k = _norm(raw)
    if not k:
        return None
    for h in ALL_HEROES:
        if _norm(h) == k:
            return h
    pre = [h for h in ALL_HEROES if _norm(h).startswith(k)]
    if len(pre) == 1:
        return pre[0]
    sub = [h for h in ALL_HEROES if k in _norm(h)]
    if len(sub) == 1:
        return sub[0]
    return None


# ── Dotabuff fetching ────────────────────────────────────────
BASE = 'https://www.dotabuff.com'
HEADERS = {
    'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/126.0.0.0 Safari/537.36'),
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
    'Referer': 'https://www.dotabuff.com/heroes',
}


def to_slug(hero_name):
    slug = re.sub(r"['\u2019]", '', hero_name.strip().lower())
    slug = re.sub(r'[^a-z0-9]+', '-', slug)
    return slug.strip('-')


def _get(url):
    errors = []
    try:                                        # Chrome TLS fingerprint
        from curl_cffi import requests as curl_requests
        r = curl_requests.get(url, impersonate='chrome', timeout=20)
        if r.status_code == 404:
            raise RuntimeError('Hero not found on Dotabuff')
        if r.status_code < 400:
            return r.text
        errors.append('curl_cffi: HTTP %s' % r.status_code)
    except ImportError:
        errors.append('curl_cffi not installed')
    except RuntimeError:
        raise
    except Exception as e:
        errors.append('curl_cffi: %s' % e)
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code == 404:
            raise RuntimeError('Hero not found on Dotabuff')
        if r.status_code < 400:
            return r.text
        errors.append('requests: HTTP %s' % r.status_code)
    except RuntimeError:
        raise
    except Exception as e:
        errors.append('requests: %s' % e)
    raise RuntimeError('Blocked by Dotabuff. Tried: ' + '; '.join(errors))


def fetch_matchups(hero_name, period='month'):
    """{enemy_lowercase: disadvantage%} from the hero's Counters page."""
    url = '%s/heroes/%s/counters?date=%s' % (BASE, to_slug(hero_name), period)
    soup = BeautifulSoup(_get(url), 'html.parser')
    own = to_slug(hero_name)
    best = {}
    for t in soup.find_all('table'):
        head = t.find('thead')
        if not head:
            continue
        ht = head.get_text(' ').lower()
        if 'disadvantage' not in ht:
            continue
        parsed = _parse_table(t, own)
        if 'matches' in ht and parsed:
            return parsed                       # the full MATCHUPS table
        if len(parsed) > len(best):
            best = parsed
    if not best:
        raise RuntimeError('Matchups table not found')
    return best


def _parse_table(table, own_slug):
    pct = re.compile(r'^[+-]?\d+(?:\.\d+)?%$')
    out = {}
    body = table.find('tbody') or table
    for tr in body.find_all('tr'):
        name, link_slug = None, None
        for link in tr.find_all('a', href=re.compile(r'/heroes/')):
            m = re.search(r'/heroes/([a-z0-9-]+)', link.get('href', ''))
            if m:
                link_slug = m.group(1)
            if link.get_text(strip=True):
                name = link.get_text(strip=True)
                break
        if not name and link_slug:
            name = link_slug.replace('-', ' ')
        if not name or (link_slug and link_slug == own_slug):
            continue
        disadv = None
        for td in tr.find_all('td'):
            dv = td.get('data-value')
            if dv is not None:
                try:
                    disadv = float(dv)
                    break
                except (TypeError, ValueError):
                    pass
        if disadv is None:
            for td in tr.find_all('td'):
                txt = td.get_text(strip=True)
                if pct.match(txt):
                    disadv = float(txt.rstrip('%'))
                    break
        if disadv is not None:
            out[name.lower()] = disadv
    return out


# ── Storage: matchups + favourites in one file ───────────────
def load_data():
    """-> {'heroes': {name: {...}}, 'favorites': set}. Migrates the old
    flat {name: {...}} format automatically."""
    if not os.path.exists(HEROES_FILE):
        return {'heroes': {}, 'favorites': set()}
    try:
        with open(HEROES_FILE, encoding='utf-8') as f:
            raw = json.load(f)
    except Exception:
        return {'heroes': {}, 'favorites': set()}
    if isinstance(raw, dict) and isinstance(raw.get('heroes'), dict):
        return {'heroes': raw['heroes'],
                'favorites': set(raw.get('favorites', []))}
    # old format: every saved hero was hand-picked, so treat them as favourites
    if isinstance(raw, dict):
        return {'heroes': raw, 'favorites': set(raw.keys())}
    return {'heroes': {}, 'favorites': set()}


def save_data(data):
    with open(HEROES_FILE, 'w', encoding='utf-8') as f:
        json.dump({'heroes': data['heroes'],
                   'favorites': sorted(data['favorites'])}, f, indent=2)


# ── Scoring ──────────────────────────────────────────────────
def find_match(enemy, matchups):
    k = enemy.lower().strip()
    if k in matchups:
        return matchups[k]
    for mk_, mv in matchups.items():
        if mk_.startswith(k) or k.startswith(mk_):
            return mv
    for mk_, mv in matchups.items():
        if k in mk_ or mk_ in k:
            return mv
    return None


def score_pool(heroes, enemies):
    """Rank heroes vs the enemy lineup. Lower avg disadvantage = better."""
    rows = []
    for name, data in heroes.items():
        total, matched, details = 0.0, 0, []
        for e in enemies:
            if _norm(e) == _norm(name):
                v = 0.0          # mirror matchup: Dotabuff omits self, 50/50
            else:
                v = find_match(e, data.get('matchups', {}))
            if v is not None:
                total += v
                matched += 1
            details.append((e, v))
        avg = total / matched if matched else 0.0
        rows.append({'name': name, 'avg': avg, 'matched': matched,
                     'total': len(enemies), 'details': details})
    rows.sort(key=lambda r: r['avg'])
    return rows


def verdict(avg):
    s = -avg
    if s > 2.5:
        return 'BEST PICK'
    if s > 0.5:
        return 'Good'
    if s > -0.8:
        return 'Neutral'
    if s > -2.0:
        return 'Risky'
    return 'Avoid'


# ═════════════════════════════ UI ════════════════════════════
BG = '#0c0e13'
PANEL = '#12151d'
PANEL2 = '#191d27'
LINE = '#262b38'
GOLD = '#c8aa6e'
GOLD_HI = '#e8cf95'
GREEN = '#a3c245'
RED = '#d65a45'
TEXT = '#e8e5dc'
MUTED = '#7d7871'

STAR_ON = '\u2605'
STAR_OFF = '\u2606'


class App:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        self.root = root
        self.data = load_data()
        self.msgq = queue.Queue()
        self.team = tk.StringVar(value='radiant')
        self.filter = tk.StringVar(value='Favourites')
        self.scan_busy = False
        self.debug_win = None
        self.debug_imgs = []          # keep PhotoImage refs alive
        self.last_detail = None       # last scan, for the 'fix' buttons
        self.scan_log = []
        self.dota_open = False
        self._dota_checking = False
        self.fetching = False
        self.cancel_fetch = threading.Event()

        root.title('Carry Picker')
        root.geometry('1120x740')
        root.minsize(980, 600)
        root.configure(bg=BG)
        self._styles()
        self._build()
        self._render_pool()
        self._recompute()

        threading.Thread(target=self._startup_tasks, daemon=True).start()
        root.after(150, self._drain_queue)
        root.after(500, self._dota_check_tick)

    # ── background startup ──
    def _startup_tasks(self):
        try:
            screen_reader.download_portraits(log=lambda m: self.msgq.put(('status', m)))
            screen_reader.build_library()
        except Exception as e:
            self.msgq.put(('status', 'Portrait setup failed: %s' % e))
        missing = [h for h in sorted(self.data['favorites'])
                   if not self.data['heroes'].get(h, {}).get('count')]
        if missing:
            self._fetch_many(missing, label='Fetching new favourites')
        elif self.data['favorites']:
            self.msgq.put(('status', 'Ready. Use "Refresh shown" when you want '
                                     'fresher matchup data.'))
        else:
            self.msgq.put(('status', 'Star the heroes you play, then press '
                                     '"Fetch missing" to download their matchups.'))

    # ── styles ──
    def _styles(self):
        s = self.ttk.Style()
        s.theme_use('clam')
        s.configure('Treeview', background=PANEL, fieldbackground=PANEL,
                    foreground=TEXT, rowheight=26, borderwidth=0,
                    font=('Segoe UI', 10), bordercolor=LINE,
                    lightcolor=PANEL, darkcolor=PANEL, relief='flat')
        s.configure('Treeview.Heading', background=PANEL2, foreground=MUTED,
                    borderwidth=0, font=('Segoe UI', 8, 'bold'), relief='flat',
                    bordercolor=PANEL2, lightcolor=PANEL2, darkcolor=PANEL2)
        s.map('Treeview', background=[('selected', '#232a3d')],
              foreground=[('selected', GOLD_HI)])
        s.configure('Pool.Treeview', rowheight=24, font=('Segoe UI', 9))

    def _caps(self, parent, text, bgc=BG):
        return self.tk.Label(parent, text=text.upper(), bg=bgc, fg=GOLD,
                             font=('Segoe UI', 8, 'bold'))

    def _btn(self, parent, text, cmd, gold=False, small=False):
        tk = self.tk
        return tk.Button(
            parent, text=text, command=cmd,
            bg=(GOLD if gold else PANEL2), fg=('#1d1912' if gold else TEXT),
            activebackground=(GOLD_HI if gold else LINE),
            activeforeground=('#1d1912' if gold else TEXT),
            borderwidth=0, highlightthickness=0,
            font=('Segoe UI', 8 if small else 9, 'bold' if gold else 'normal'),
            padx=8 if small else 12, pady=3 if small else 5)

    # ── layout ──
    def _build(self):
        tk = self.tk

        self.status = tk.Label(self.root, text='Starting...', bg=PANEL2, fg=MUTED,
                               font=('Segoe UI', 9), anchor='w', padx=10, pady=4)
        self.status.pack(side='bottom', fill='x')

        # ── left: hero roster ──
        left = tk.Frame(self.root, bg=PANEL, width=330)
        left.pack(side='left', fill='y')
        left.pack_propagate(False)

        tk.Label(left, text='CARRYPICKER', bg=PANEL, fg=GOLD,
                 font=('Segoe UI', 10, 'bold')).pack(anchor='w', padx=14, pady=(14, 0))
        self.dota_badge = tk.Label(left, text='\u25cb dota closed', bg=PANEL,
                                   fg=MUTED, font=('Segoe UI', 9))
        self.dota_badge.pack(anchor='w', padx=14, pady=(0, 6))

        ff = tk.Frame(left, bg=PANEL)
        ff.pack(fill='x', padx=10)
        self.filter_btns = {}
        for label in ['Favourites', 'All'] + ROLE_ORDER:
            b = tk.Button(ff, text=STAR_ON if label == 'Favourites' else label,
                          command=lambda l=label: self._set_filter(l),
                          bg=PANEL2, fg=MUTED, activebackground=LINE,
                          activeforeground=TEXT, borderwidth=0,
                          highlightthickness=0, font=('Segoe UI', 8), padx=6, pady=3)
            b.pack(side='left', padx=(0, 3))
            self.filter_btns[label] = b

        self.search = tk.Entry(left, bg=PANEL2, fg=TEXT, insertbackground=GOLD,
                               borderwidth=0, highlightthickness=1,
                               highlightbackground=LINE, highlightcolor=GOLD,
                               font=('Segoe UI', 9))
        self.search.pack(fill='x', padx=10, pady=(8, 0), ipady=4)
        self.search.bind('<KeyRelease>', lambda e: self._render_pool())

        self.pool = self.ttk.Treeview(
            left, columns=('fav', 'hero', 'role', 'data'), show='headings',
            selectmode='browse', style='Pool.Treeview')
        for col, txt, w, anchor in (('fav', '', 26, 'center'),
                                    ('hero', 'HERO', 140, 'w'),
                                    ('role', 'ROLE', 68, 'w'),
                                    ('data', 'DATA', 58, 'e')):
            self.pool.heading(col, text=txt)
            self.pool.column(col, width=w, anchor=anchor, stretch=(col == 'hero'))
        self.pool.pack(fill='both', expand=True, padx=10, pady=8)
        self.pool.tag_configure('fav', foreground=GOLD_HI)
        self.pool.tag_configure('nodata', foreground=MUTED)
        self.pool.bind('<Button-1>', self._pool_click)

        bf = tk.Frame(left, bg=PANEL)
        bf.pack(fill='x', padx=10, pady=(0, 10))
        self._btn(bf, 'Fetch missing', self._fetch_missing, gold=True, small=True
                  ).pack(side='left')
        self._btn(bf, 'Refresh shown', self._refresh_shown, small=True
                  ).pack(side='left', padx=4)
        self.stop_btn = self._btn(bf, 'Stop', self._stop_fetch, small=True)
        self.stop_btn.pack(side='left')
        self.stop_btn.config(state='disabled')

        # ── right: enemies + results ──
        right = tk.Frame(self.root, bg=BG)
        right.pack(side='left', fill='both', expand=True, padx=18, pady=14)

        toprow = tk.Frame(right, bg=BG)
        toprow.pack(fill='x')
        self._caps(toprow, 'Enemy picks').pack(side='left')
        tk.Label(toprow, text='   my team:', bg=BG, fg=MUTED,
                 font=('Segoe UI', 9)).pack(side='left')
        for team, color in (('radiant', GREEN), ('dire', RED)):
            tk.Radiobutton(toprow, text=team.capitalize(), value=team,
                           variable=self.team, bg=BG, fg=color,
                           selectcolor=PANEL2, activebackground=BG,
                           activeforeground=color, borderwidth=0,
                           highlightthickness=0, font=('Segoe UI', 9)
                           ).pack(side='left', padx=2)

        ef = tk.Frame(right, bg=BG)
        ef.pack(fill='x', pady=(8, 4))
        self.enemy_entries = []
        for i in range(5):
            e = tk.Entry(ef, bg=PANEL, fg=TEXT, insertbackground=GOLD,
                         borderwidth=0, highlightthickness=1,
                         highlightbackground=LINE, highlightcolor=GOLD,
                         justify='center', font=('Segoe UI', 10))
            e.grid(row=0, column=i, sticky='ew', padx=(0 if i == 0 else 6, 0), ipady=8)
            ef.columnconfigure(i, weight=1)
            e.bind('<Return>', lambda ev, i=i: self._enemy_enter(i))
            e.bind('<FocusOut>', lambda ev, i=i: self._enemy_canon(i))
            e.bind('<KeyRelease>', lambda ev: self._recompute())
            self.enemy_entries.append(e)

        sf = tk.Frame(right, bg=BG)
        sf.pack(fill='x', pady=(2, 8))
        self._btn(sf, 'Scan screen now', self._scan_once, gold=True).pack(side='left')
        self._btn(sf, 'Clear', self._clear_enemies).pack(side='left', padx=(10, 0))
        self._btn(sf, 'Scan debug', self._open_debug).pack(side='right')

        head = tk.Frame(right, bg=BG)
        head.pack(fill='x', pady=(10, 4))
        self._caps(head, 'Pick order').pack(side='left')
        self.pick_scope = tk.Label(head, text='', bg=BG, fg=MUTED,
                                   font=('Segoe UI', 9))
        self.pick_scope.pack(side='left', padx=8)

        self.tree = self.ttk.Treeview(
            right, columns=('rank', 'hero', 'role', 'score', 'verdict'),
            show='headings', selectmode='browse')
        for col, txt, w, anchor in (('rank', '#', 40, 'center'),
                                    ('hero', 'HERO', 190, 'w'),
                                    ('role', 'ROLE', 80, 'w'),
                                    ('score', 'ADVANTAGE', 110, 'e'),
                                    ('verdict', 'VERDICT', 110, 'center')):
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, anchor=anchor, stretch=(col == 'hero'))
        self.tree.pack(fill='both', expand=True)
        self.tree.tag_configure('best', foreground=GOLD_HI)
        self.tree.tag_configure('good', foreground=GREEN)
        self.tree.tag_configure('bad', foreground=RED)
        self.tree.tag_configure('neutral', foreground=TEXT)
        self.tree.bind('<<TreeviewSelect>>', lambda e: self._show_detail())

        self.detail = tk.Label(right, text='', bg=BG, fg=MUTED,
                               font=('Segoe UI', 9), anchor='w', justify='left')
        self.detail.pack(fill='x', pady=(6, 0))

        self._paint_filter_btns()

    # ── roster ──
    def _set_filter(self, label):
        self.filter.set(label)
        self._paint_filter_btns()
        self._render_pool()
        self._recompute()

    def _paint_filter_btns(self):
        cur = self.filter.get()
        for label, b in self.filter_btns.items():
            on = (label == cur)
            b.config(bg=GOLD if on else PANEL2, fg='#1d1912' if on else MUTED)

    def _visible_heroes(self):
        f = self.filter.get()
        q = _norm(self.search.get()) if hasattr(self, 'search') else ''
        out = []
        for h in ALL_HEROES:
            if f == 'Favourites' and h not in self.data['favorites']:
                continue
            if f in ROLE_ORDER and HERO_ROLES.get(h) != f:
                continue
            if q and q not in _norm(h):
                continue
            out.append(h)
        return out

    def _render_pool(self):
        self.pool.delete(*self.pool.get_children())
        heroes = self.data['heroes']
        for h in self._visible_heroes():
            fav = h in self.data['favorites']
            entry = heroes.get(h)
            if entry and entry.get('count'):
                dtxt = str(entry['count'])
                if entry.get('fetched'):
                    d = int((time.time() - entry['fetched']) / 86400)
                    dtxt = 'today' if d == 0 else '%dd' % d
                tags = ('fav',) if fav else ()
            else:
                dtxt = '\u2014'
                tags = ('fav',) if fav else ('nodata',)
            self.pool.insert('', 'end', iid=h,
                             values=(STAR_ON if fav else STAR_OFF, h,
                                     HERO_ROLES.get(h, ''), dtxt), tags=tags)

    def _pool_click(self, event):
        row = self.pool.identify_row(event.y)
        if not row:
            return
        if self.pool.identify_column(event.x) == '#1':   # star toggles favourite
            if row in self.data['favorites']:
                self.data['favorites'].discard(row)
            else:
                self.data['favorites'].add(row)
                if not self.data['heroes'].get(row, {}).get('count'):
                    self._fetch_async([row], label='Fetching')
            save_data(self.data)
            self._render_pool()
            self._recompute()

    # ── fetching ──
    def _fetch_async(self, names, label='Fetching'):
        if self.fetching:
            self._set_status('Already fetching -- press Stop first.')
            return
        threading.Thread(target=self._fetch_many, args=(names, label),
                         daemon=True).start()

    def _fetch_many(self, names, label='Fetching'):
        names = [n for n in names if n]
        if not names:
            return
        self.fetching = True
        self.cancel_fetch.clear()
        self.msgq.put(('fetching', True))
        ok = fail = 0
        stopped = False
        for i, name in enumerate(names, 1):
            if self.cancel_fetch.is_set():
                stopped = True
                self.msgq.put(('status', 'Stopped -- %d of %d done.'
                               % (i - 1, len(names))))
                break
            self.msgq.put(('status', '%s: %s (%d/%d)' % (label, name, i, len(names))))
            try:
                period = self.data['heroes'].get(name, {}).get('period', 'month')
                m = fetch_matchups(name, period)
                self.data['heroes'][name] = {
                    'matchups': m, 'count': len(m),
                    'fetched': time.time(), 'period': period}
                save_data(self.data)
                self.msgq.put(('pool', None))
                ok += 1
            except Exception as e:
                fail += 1
                self.msgq.put(('status', '%s failed: %s' % (name, e)))
                time.sleep(1.0)
            time.sleep(1.5)                    # be polite to Dotabuff
        if not stopped:
            self.msgq.put(('status', '%s done -- %d updated%s.'
                           % (label, ok, ', %d failed' % fail if fail else '')))
        self.fetching = False
        self.msgq.put(('fetching', False))
        self.msgq.put(('pool', None))

    def _fetch_missing(self):
        shown = self._visible_heroes()
        missing = [h for h in shown
                   if not self.data['heroes'].get(h, {}).get('count')]
        if not missing:
            self._set_status('All %d shown heroes already have data.' % len(shown))
            return
        self._fetch_async(missing, label='Fetching missing')

    def _refresh_shown(self):
        shown = [h for h in self._visible_heroes()
                 if self.data['heroes'].get(h, {}).get('count')]
        if not shown:
            self._set_status('Nothing to refresh in this filter.')
            return
        self._fetch_async(shown, label='Refreshing')

    def _stop_fetch(self):
        self.cancel_fetch.set()
        self._set_status('Stopping after the current hero...')

    # ── enemy entries ──
    def _enemy_canon(self, i):
        e = self.enemy_entries[i]
        canon = canonical_hero(e.get())
        if canon and canon != e.get():
            e.delete(0, 'end')
            e.insert(0, canon)
        self._recompute()

    def _enemy_enter(self, i):
        self._enemy_canon(i)
        if i + 1 < 5:
            self.enemy_entries[i + 1].focus_set()

    def _clear_enemies(self):
        for e in self.enemy_entries:
            e.delete(0, 'end')
        self._recompute()

    def _get_enemies(self):
        return [e.get().strip() for e in self.enemy_entries if e.get().strip()]

    # ── scanning ──
    def _scan_once(self):
        if self.scan_busy:
            return
        self.scan_busy = True
        self._set_status('Scanning screen...')
        threading.Thread(target=self._scan_worker, daemon=True).start()

    def _scan_worker(self):
        try:
            detail = screen_reader.scan_detailed(self.team.get())
            seen = [s['name'] for s in detail['slots']] if detail['slots'] else [None] * 5
            self.msgq.put(('scan_detail', detail))
            for note in detail['notes']:
                self.msgq.put(('scan_log', note))
            found = [s for s in seen if s]
            self.msgq.put(('scan', seen))
            self.msgq.put(('status',
                           'Scan: ' + (', '.join(found) if found else 'no heroes detected')))
        except Exception as e:
            self.msgq.put(('scan_log', 'Scan failed: %s' % e))
            self.msgq.put(('status', 'Scan failed: %s' % e))
        finally:
            self.scan_busy = False

    def _apply_scan(self, stable):
        for i, name in enumerate(stable):
            if name:
                e = self.enemy_entries[i]
                if e.get().strip() != name:
                    e.delete(0, 'end')
                    e.insert(0, name)
        self._recompute()

    # ── results ──
    def _recompute(self):
        enemies = self._get_enemies()
        sel = self.tree.selection()
        prev = sel[0] if sel else None          # keep the user's chosen row
        self.tree.delete(*self.tree.get_children())
        self._rows = []
        shown = self._visible_heroes()
        pool = {h: self.data['heroes'][h] for h in shown
                if self.data['heroes'].get(h, {}).get('count')}
        self.pick_scope.config(
            text='ranking %d of %d shown heroes' % (len(pool), len(shown)))
        if not enemies:
            self.detail.config(text='Enter enemy picks (or scan the screen) '
                                    'to see recommendations.')
            return
        if not pool:
            self.detail.config(text='No matchup data for this filter yet -- '
                                    'press "Fetch missing".')
            return
        self._rows = score_pool(pool, enemies)
        for i, r in enumerate(self._rows):
            s = -r['avg']
            v = verdict(r['avg'])
            tag = ('best' if i == 0 and v in ('BEST PICK', 'Good') else
                   'good' if s > 0.5 else
                   'bad' if s < -0.8 else 'neutral')
            miss = '  (%d unknown)' % (r['total'] - r['matched']) \
                if r['matched'] < r['total'] else ''
            star = STAR_ON + ' ' if r['name'] in self.data['favorites'] else ''
            self.tree.insert('', 'end', iid=r['name'], values=(
                '%d' % (i + 1), star + r['name'] + miss,
                HERO_ROLES.get(r['name'], ''),
                '%s%.2f%%' % ('+' if s >= 0 else '', s), v), tags=(tag,))
        rows = self.tree.get_children()
        if prev and prev in rows:
            self.tree.selection_set(prev)       # same hero, wherever it ranks now
        elif rows:
            self.tree.selection_set(rows[0])
        self._show_detail()

    def _show_detail(self):
        if not getattr(self, '_rows', None):
            return
        sel = self.tree.selection()
        if not sel:
            return
        name = sel[0]
        r = next((x for x in self._rows if x['name'] == name), None)
        if r is None:
            return
        # Dotabuff reports "disadvantage" (higher = worse for this hero); flip
        # it so the sign means the same thing as the ADVANTAGE column.
        parts = ['%s: %s' % (e, '?' if v is None else '%+.2f%%' % -v)
                 for e, v in r['details']]
        self.detail.config(text='%s vs  ' % r['name'] + '   '.join(parts))

    # ── dota presence ──
    def _dota_check_tick(self):
        if not self._dota_checking:
            self._dota_checking = True
            threading.Thread(target=self._dota_check_worker, daemon=True).start()
        self.root.after(30000, self._dota_check_tick)

    def _dota_check_worker(self):
        try:
            running = dota_running()
            if running != self.dota_open:
                self.dota_open = running
                self.msgq.put(('scan_log',
                               'Dota detected.' if running else 'Dota closed.'))
                self.msgq.put(('dota_badge', running))
        finally:
            self._dota_checking = False

    def _update_badge(self, running):
        if running:
            self.dota_badge.config(text='\u25cf dota open', fg=GREEN)
        else:
            self.dota_badge.config(text='\u25cb dota closed', fg=MUTED)

    # ── scan debug window ──
    def _open_debug(self):
        tk = self.tk
        if self.debug_win and self.debug_win.winfo_exists():
            self.debug_win.lift()
            return
        w = tk.Toplevel(self.root)
        w.title('Scan debug')
        w.configure(bg=BG)
        w.geometry('840x470')
        self.debug_win = w

        tk.Label(w, text='WHAT THE SCANNER SEES (last scan)  \u00b7  lower number = '
                         'closer match, above 0.70 is rejected  \u00b7  "fix" teaches it',
                 bg=BG, fg=GOLD,
                 font=('Segoe UI', 8, 'bold')).pack(anchor='w', padx=12, pady=(10, 4))
        row = tk.Frame(w, bg=BG)
        row.pack(fill='x', padx=12)
        self.debug_slots = []
        for i in range(5):
            cell = tk.Frame(row, bg=PANEL)
            cell.grid(row=0, column=i, padx=(0 if i == 0 else 6, 0), sticky='n')
            imglbl = tk.Label(cell, bg=PANEL, text='(no scan yet)', fg=MUTED,
                              width=20, height=4, font=('Segoe UI', 8))
            imglbl.pack()
            name = tk.Label(cell, text='slot %d' % (i + 1), bg=PANEL, fg=TEXT,
                            font=('Segoe UI', 9, 'bold'))
            name.pack()
            score = tk.Label(cell, text='', bg=PANEL, fg=MUTED, font=('Segoe UI', 8))
            score.pack()
            tk.Button(cell, text='fix', command=lambda i=i: self._teach_slot(i),
                      bg=PANEL2, fg=MUTED, activebackground=LINE, borderwidth=0,
                      highlightthickness=0, font=('Segoe UI', 8), padx=8
                      ).pack(pady=(2, 5))
            self.debug_slots.append((imglbl, name, score))

        tk.Label(w, text='SCAN LOG', bg=BG, fg=GOLD,
                 font=('Segoe UI', 8, 'bold')).pack(anchor='w', padx=12, pady=(12, 4))
        self.debug_log = tk.Text(w, bg=PANEL, fg=TEXT, borderwidth=0,
                                 highlightthickness=0, font=('Consolas', 9),
                                 state='disabled', wrap='word')
        self.debug_log.pack(fill='both', expand=True, padx=12, pady=(0, 12))
        self._refresh_debug_log()

    def _teach_slot(self, i):
        """Tell the scanner what this slot really is; the crop becomes a
        template, so the same screen matches exactly next time."""
        from tkinter import simpledialog, messagebox
        detail = self.last_detail
        if not detail or i >= len(detail['slots']) or detail['slots'][i]['crop'] is None:
            messagebox.showinfo('Fix slot', 'Run a scan first.', parent=self.debug_win)
            return
        answer = simpledialog.askstring(
            'Fix slot %d' % (i + 1),
            'Which hero is in this slot?\n'
            'Name or shorthand (mk, am, qop...).\n'
            'Leave blank if the slot is EMPTY (no hero picked yet).',
            parent=self.debug_win)
        if answer is None:
            return
        answer = answer.strip()
        hero = None
        if answer:
            hero = canonical_hero(answer)
            if not hero:
                messagebox.showerror('Fix slot', 'Unknown hero: %s' % answer,
                                     parent=self.debug_win)
                return
        try:
            screen_reader.learn_slot(detail['slots'][i]['crop'], hero)
        except Exception as e:
            messagebox.showerror('Fix slot', 'Could not save: %s' % e,
                                 parent=self.debug_win)
            return
        self._log_scan('Learned slot %d as %s -- rescan to confirm.'
                       % (i + 1, hero or 'EMPTY'))
        self._set_status('Learned %s. Scan again to confirm.' % (hero or 'empty slot'))

    def _log_scan(self, text):
        self.scan_log.append('[%s] %s' % (time.strftime('%H:%M:%S'), text))
        self.scan_log = self.scan_log[-200:]
        self._refresh_debug_log()

    def _refresh_debug_log(self):
        if not (self.debug_win and self.debug_win.winfo_exists()):
            return
        self.debug_log.config(state='normal')
        self.debug_log.delete('1.0', 'end')
        self.debug_log.insert('1.0', '\n'.join(self.scan_log[-40:]) or
                              'No scans logged yet.')
        self.debug_log.see('end')
        self.debug_log.config(state='disabled')

    def _update_debug(self, detail):
        self.last_detail = detail
        if detail['slots']:
            parts = []
            for s in detail['slots']:
                parts.append('%s(%.2f)' % (s['raw_name'], s['score'])
                             if s['raw_name'] else '-')
            self._log_scan('scan: ' + ' | '.join(parts))
        if not (self.debug_win and self.debug_win.winfo_exists()):
            return
        from PIL import ImageTk
        self.debug_imgs = []
        for i, (imglbl, namelbl, scorelbl) in enumerate(self.debug_slots):
            if i >= len(detail['slots']):
                imglbl.config(image='', text='(no data)')
                continue
            s = detail['slots'][i]
            if s['crop'] is not None:
                photo = ImageTk.PhotoImage(s['crop'].resize((142, 76)))
                self.debug_imgs.append(photo)
                imglbl.config(image=photo, text='', width=142, height=76)
            shown = s['name'] or ('(%s?)' % s['raw_name'] if s['raw_name'] else 'empty')
            namelbl.config(text=shown, fg=GOLD_HI if s['name'] else MUTED)
            sc = s['score']
            if sc == float('inf'):
                scorelbl.config(text='empty slot', fg=MUTED)
            elif sc > screen_reader.MATCH_THRESHOLD:
                scorelbl.config(text='rejected \u00b7 %.2f' % sc, fg=MUTED)
            elif sc < 0.40:
                scorelbl.config(text='strong \u00b7 %.2f' % sc, fg=GREEN)
            elif sc < 0.55:
                scorelbl.config(text='good \u00b7 %.2f' % sc, fg=GREEN)
            else:
                scorelbl.config(text='weak \u00b7 %.2f' % sc, fg=GOLD)
        self._refresh_debug_log()

    # ── plumbing ──
    def _set_status(self, text):
        self.status.config(text=text)

    def _set_fetching(self, on):
        self.stop_btn.config(state='normal' if on else 'disabled')

    def _drain_queue(self):
        try:
            while True:
                kind, payload = self.msgq.get_nowait()
                if kind == 'status':
                    self._set_status(payload)
                elif kind == 'pool':
                    self._render_pool()
                    self._recompute()
                elif kind == 'scan':
                    self._apply_scan(payload)
                elif kind == 'scan_detail':
                    self._update_debug(payload)
                elif kind == 'scan_log':
                    self._log_scan(payload)
                elif kind == 'dota_badge':
                    self._update_badge(payload)
                elif kind == 'fetching':
                    self._set_fetching(payload)
        except queue.Empty:
            pass
        self.root.after(150, self._drain_queue)


def main():
    import tkinter as tk
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == '__main__':
    main()