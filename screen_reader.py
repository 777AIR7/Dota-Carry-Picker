"""
Screen-based enemy pick detection for the Dota 2 hero-select screen.

Reads the five enemy hero portraits off the top bar:
  1. First run downloads all hero portraits from the Steam CDN into a
     `portraits/` folder next to the app (one-time, ~5 MB).
  2. scan() screenshots the five enemy portrait slots (positions measured
     from a real 1440p screenshot, scaled to any 16:9 resolution) and
     matches each against the portrait library.

Passive screen capture only -- same as OBS. Nothing touches the game.

Test from a terminal:
    python screen_reader.py test                 # capture the live screen
    python screen_reader.py test shot.png        # or a saved screenshot
    python screen_reader.py test shot.png dire   # if you're on Dire
"""

import os
import re
import sys
import time
import numpy as np
from PIL import Image

# ── Hero roster: Steam-internal key -> display name ──────────
# The internal keys are also the CDN portrait filenames.
KEY_TO_NAME = {
    'abaddon': 'Abaddon', 'alchemist': 'Alchemist',
    'ancient_apparition': 'Ancient Apparition', 'antimage': 'Anti-Mage',
    'arc_warden': 'Arc Warden', 'axe': 'Axe', 'bane': 'Bane',
    'batrider': 'Batrider', 'beastmaster': 'Beastmaster',
    'bloodseeker': 'Bloodseeker', 'bounty_hunter': 'Bounty Hunter',
    'brewmaster': 'Brewmaster', 'bristleback': 'Bristleback',
    'broodmother': 'Broodmother', 'centaur': 'Centaur Warrunner',
    'chaos_knight': 'Chaos Knight', 'chen': 'Chen', 'clinkz': 'Clinkz',
    'rattletrap': 'Clockwerk', 'crystal_maiden': 'Crystal Maiden',
    'dark_seer': 'Dark Seer', 'dark_willow': 'Dark Willow',
    'dawnbreaker': 'Dawnbreaker', 'dazzle': 'Dazzle',
    'death_prophet': 'Death Prophet', 'disruptor': 'Disruptor',
    'doom_bringer': 'Doom', 'dragon_knight': 'Dragon Knight',
    'drow_ranger': 'Drow Ranger', 'earth_spirit': 'Earth Spirit',
    'earthshaker': 'Earthshaker', 'elder_titan': 'Elder Titan',
    'ember_spirit': 'Ember Spirit', 'enchantress': 'Enchantress',
    'enigma': 'Enigma', 'faceless_void': 'Faceless Void',
    'grimstroke': 'Grimstroke', 'gyrocopter': 'Gyrocopter',
    'hoodwink': 'Hoodwink', 'huskar': 'Huskar', 'invoker': 'Invoker',
    'wisp': 'Io', 'jakiro': 'Jakiro', 'juggernaut': 'Juggernaut',
    'keeper_of_the_light': 'Keeper of the Light', 'kez': 'Kez',
    'kunkka': 'Kunkka', 'legion_commander': 'Legion Commander',
    'leshrac': 'Leshrac', 'lich': 'Lich', 'life_stealer': 'Lifestealer',
    'lina': 'Lina', 'lion': 'Lion', 'lone_druid': 'Lone Druid',
    'luna': 'Luna', 'lycan': 'Lycan', 'magnataur': 'Magnus',
    'marci': 'Marci', 'mars': 'Mars', 'medusa': 'Medusa', 'meepo': 'Meepo',
    'mirana': 'Mirana', 'monkey_king': 'Monkey King',
    'morphling': 'Morphling', 'muerta': 'Muerta', 'naga_siren': 'Naga Siren',
    'furion': "Nature's Prophet", 'necrolyte': 'Necrophos',
    'night_stalker': 'Night Stalker', 'nyx_assassin': 'Nyx Assassin',
    'ogre_magi': 'Ogre Magi', 'omniknight': 'Omniknight', 'oracle': 'Oracle',
    'obsidian_destroyer': 'Outworld Destroyer', 'pangolier': 'Pangolier',
    'phantom_assassin': 'Phantom Assassin', 'phantom_lancer': 'Phantom Lancer',
    'phoenix': 'Phoenix', 'primal_beast': 'Primal Beast', 'puck': 'Puck',
    'pudge': 'Pudge', 'pugna': 'Pugna', 'queenofpain': 'Queen of Pain',
    'razor': 'Razor', 'riki': 'Riki', 'ringmaster': 'Ringmaster',
    'rubick': 'Rubick', 'sand_king': 'Sand King', 'shadow_demon': 'Shadow Demon',
    'nevermore': 'Shadow Fiend', 'shadow_shaman': 'Shadow Shaman',
    'silencer': 'Silencer', 'skywrath_mage': 'Skywrath Mage',
    'slardar': 'Slardar', 'slark': 'Slark', 'snapfire': 'Snapfire',
    'sniper': 'Sniper', 'spectre': 'Spectre', 'spirit_breaker': 'Spirit Breaker',
    'storm_spirit': 'Storm Spirit', 'sven': 'Sven', 'techies': 'Techies',
    'templar_assassin': 'Templar Assassin', 'terrorblade': 'Terrorblade',
    'tidehunter': 'Tidehunter', 'shredder': 'Timbersaw', 'tinker': 'Tinker',
    'tiny': 'Tiny', 'treant': 'Treant Protector', 'troll_warlord': 'Troll Warlord',
    'tusk': 'Tusk', 'abyssal_underlord': 'Underlord', 'undying': 'Undying',
    'ursa': 'Ursa', 'vengefulspirit': 'Vengeful Spirit',
    'venomancer': 'Venomancer', 'viper': 'Viper', 'visage': 'Visage',
    'void_spirit': 'Void Spirit', 'warlock': 'Warlock', 'weaver': 'Weaver',
    'windrunner': 'Windranger', 'winter_wyvern': 'Winter Wyvern',
    'witch_doctor': 'Witch Doctor', 'skeleton_king': 'Wraith King',
    'zuus': 'Zeus',
}
ALL_HEROES = sorted(KEY_TO_NAME.values())

# ── Layout (fractions of a 16:9 screen, measured at 2560x1440) ──
LAYOUT = {
    'ally_x0':  280 / 2560,     # first slot of the left block
    'enemy_x0': 1476 / 2560,    # first slot of the right block
    'pitch':    165 / 2560,     # distance between slot lefts
    'w':        142 / 2560,     # portrait width
    'y0':       8 / 1440,       # below the player-color bar
    'h':        76 / 1440,      # portrait height
}

THUMB = (40, 22)                # comparison size (w, h)
# Scores are contrast-normalized distances: 0 = identical, ~2 = unrelated.
# A real portrait match lands well under 1; Dota UI panels land above it.
# Calibrated from real screenshots: genuine portraits score 0.11-0.39, while
# player rank medals (shown for players who haven't picked yet) and dashboard
# UI score 0.84-1.41. 0.70 sits in the empty gap between them.
MATCH_THRESHOLD = 0.70          # max distance to accept a match
MARGIN_RATIO = 0.92             # best must beat the runner-up hero by this much
EMPTY_STD = 14.0                # crops flatter than this = unpicked slot

# The top bar shows a zoomed, off-centre cut of the full portrait art, and the
# exact framing isn't documented. Rather than guess one crop, every hero is
# stored at a grid of framings and the closest one wins.
ZOOMS = (1.00, 1.05, 1.12, 1.20)
CENTRES_Y = (0.32, 0.38, 0.44)
CENTRES_X = (0.46, 0.52, 0.58, 0.64)
CACHE_FILE = 'portrait_cache.npz'
LEARNED_DIR_NAME = 'learned'    # crops you corrected by hand, used as templates
EMPTY_LABEL = '__empty__'       # background class: "no hero in this slot"
MONITOR = 1                     # mss monitor index (1 = primary)

def _base_dir():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

PORTRAIT_DIR = os.path.join(_base_dir(), 'portraits')
LEARNED_DIR = os.path.join(_base_dir(), LEARNED_DIR_NAME)
CDN = 'https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes/{}.png'


# ── Portrait library ─────────────────────────────────────────
def download_portraits(log=print):
    """Fetch every hero portrait (256x144 png) from the Steam CDN (one-time)."""
    import requests
    os.makedirs(PORTRAIT_DIR, exist_ok=True)
    have = {f[:-4] for f in os.listdir(PORTRAIT_DIR) if f.endswith('.png')}
    missing = [k for k in KEY_TO_NAME if k not in have]
    if not missing:
        return 0
    log(f'Downloading {len(missing)} hero portraits (one-time)...')
    ok = 0
    for key in missing:
        try:
            r = requests.get(CDN.format(key), timeout=15)
            if r.status_code == 200 and r.content[:4] == b'\x89PNG':
                with open(os.path.join(PORTRAIT_DIR, key + '.png'), 'wb') as f:
                    f.write(r.content)
                ok += 1
        except Exception as e:
            log(f'portrait {key} failed: {e}')
    log(f'Portraits ready ({ok} downloaded).')
    return ok


_library = None


def _safe_name(label):
    return re.sub(r'[^A-Za-z0-9]+', '_', label).strip('_')


def learn_slot(crop_img, hero_name=None):
    """Save a corrected slot crop as a template.

    hero_name=None marks the crop as an empty slot (background class), so
    rank medals and other non-portrait panels stop being matched to heroes.
    """
    os.makedirs(LEARNED_DIR, exist_ok=True)
    label = hero_name or EMPTY_LABEL
    stamp = int(time.time() * 1000)
    fname = f'{_safe_name(label)}__{stamp}.png'
    crop_img.save(os.path.join(LEARNED_DIR, fname))
    build_library(force=True)               # take effect immediately
    return fname


def _learned_files():
    if not os.path.isdir(LEARNED_DIR):
        return []
    return sorted(f for f in os.listdir(LEARNED_DIR) if f.endswith('.png'))


def _label_from_filename(fname):
    stem = fname[:-4].rsplit('__', 1)[0]
    if stem == _safe_name(EMPTY_LABEL):
        return EMPTY_LABEL
    for display in KEY_TO_NAME.values():    # map sanitized name back
        if _safe_name(display) == stem:
            return display
    return None


def _cache_path():
    return os.path.join(_base_dir(), CACHE_FILE)


def _signature(n_files):
    learned = _learned_files()
    return (f'{n_files}|{len(learned)}|{learned[-1] if learned else "-"}'
            f'|{THUMB}|{ZOOMS}|{CENTRES_Y}|{CENTRES_X}')


def build_library(force=False):
    """Build (or load) the template matrix.

    Returns {'names': [...], 'ids': int array, 'mat': (N, D) float32}
    where each row is a contrast-normalized, flattened portrait framing.
    Matching is a single matrix multiply, so a large grid stays fast.
    """
    global _library
    if _library is not None and not force:
        return _library
    if not os.path.isdir(PORTRAIT_DIR):
        _library = {'names': [], 'ids': np.zeros(0, dtype=np.int32),
                    'mat': np.zeros((0, 1), dtype=np.float32)}
        return _library

    files = sorted(f for f in os.listdir(PORTRAIT_DIR)
                   if f.endswith('.png') and f[:-4] in KEY_TO_NAME)
    sig = _signature(len(files))

    if not force:                                   # try the disk cache
        try:
            data = np.load(_cache_path(), allow_pickle=True)
            if str(data['sig']) == sig:
                _library = {'names': list(data['names']),
                            'ids': data['ids'], 'mat': data['mat']}
                return _library
        except Exception:
            pass

    names, ids, rows = [], [], []
    target_aspect = THUMB[0] / THUMB[1]
    for fname in files:
        display = KEY_TO_NAME[fname[:-4]]
        try:
            img = Image.open(os.path.join(PORTRAIT_DIR, fname)).convert('RGB')
        except Exception:
            continue
        hero_id = len(names)
        names.append(display)
        W, H = img.size
        for zoom in ZOOMS:
            cw = W / zoom
            ch = cw / target_aspect
            for cyf in CENTRES_Y:
                for cxf in CENTRES_X:
                    cx, cy = W * cxf, H * cyf
                    box = (max(0, cx - cw / 2), max(0, cy - ch / 2),
                           min(W, cx + cw / 2), min(H, cy + ch / 2))
                    thumb = img.crop(box).resize(THUMB, Image.BILINEAR)
                    norm = _normalize(np.asarray(thumb, dtype=np.float32))
                    if norm is not None:
                        rows.append(norm.ravel())
                        ids.append(hero_id)

    # corrected crops from the user's own screen: exact templates, no framing
    # guesswork needed, so they dominate whenever they apply.
    empty_id = None
    for fname in _learned_files():
        label = _label_from_filename(fname)
        if label is None:
            continue
        try:
            img = Image.open(os.path.join(LEARNED_DIR, fname)).convert('RGB')
        except Exception:
            continue
        norm = _normalize(np.asarray(img.resize(THUMB, Image.BILINEAR),
                                     dtype=np.float32))
        if norm is None:
            continue
        if label == EMPTY_LABEL:
            if empty_id is None:
                empty_id = len(names)
                names.append(EMPTY_LABEL)
            hid = empty_id
        elif label in names:
            hid = names.index(label)
        else:
            hid = len(names)
            names.append(label)
        rows.append(norm.ravel())
        ids.append(hid)

    mat = (np.asarray(rows, dtype=np.float32) if rows
           else np.zeros((0, 1), dtype=np.float32))
    ids = np.asarray(ids, dtype=np.int32)
    _library = {'names': names, 'ids': ids, 'mat': mat}
    try:
        np.savez_compressed(_cache_path(), sig=sig, names=np.array(names),
                            ids=ids, mat=mat)
    except Exception:
        pass
    return _library


def library_ready():
    return build_library()['mat'].shape[0] > 0


# ── Capture & match ──────────────────────────────────────────
def capture_screen():
    import mss
    with mss.mss() as sct:
        mon = sct.monitors[MONITOR]
        shot = sct.grab(mon)
        return Image.frombytes('RGB', shot.size, shot.bgra, 'raw', 'BGRX')


def slot_boxes(img_w, img_h, side):
    x0 = LAYOUT['enemy_x0'] if side == 'right' else LAYOUT['ally_x0']
    boxes = []
    for i in range(5):
        x = (x0 + i * LAYOUT['pitch']) * img_w
        y = LAYOUT['y0'] * img_h
        boxes.append((int(x), int(y),
                      int(x + LAYOUT['w'] * img_w),
                      int(y + LAYOUT['h'] * img_h)))
    return boxes


def _normalize(arr):
    """Zero-mean, unit-variance per channel-stack: makes matching independent
    of brightness/contrast so a dark UI panel can't 'look like' a dark hero."""
    a = arr - arr.mean()
    s = a.std()
    if s < 1e-6:
        return None
    return a / s


def match_slot(crop_img, library):
    """Return (display_name or None, score) for one slot crop.

    Both crop and templates are contrast-normalized, so for unit-variance
    vectors mean((a-b)^2) == 2 - 2*dot(a,b)/D -- the whole library is scored
    with one matrix multiply.

    Two guards against matching random UI:
      * absolute: the best distance must be under MATCH_THRESHOLD
      * relative: it must be clearly better than the next-best *different*
        hero, otherwise the crop resembles nothing in particular.
    """
    mat = library['mat']
    if mat.shape[0] == 0:
        return None, float('inf')
    arr = np.asarray(crop_img.resize(THUMB, Image.BILINEAR), dtype=np.float32)
    if arr.std() < EMPTY_STD:                 # dark empty slot
        return None, float('inf')
    norm = _normalize(arr)
    if norm is None:
        return None, float('inf')
    q = norm.ravel()
    dist = 2.0 - 2.0 * (mat @ q) / q.size
    i = int(np.argmin(dist))
    best_score = float(dist[i])
    best_id = int(library['ids'][i])
    best_name = library['names'][best_id]
    if best_name == EMPTY_LABEL:              # learned "no hero here" panel
        return None, best_score
    if best_score > MATCH_THRESHOLD:
        return None, best_score
    others = dist[library['ids'] != best_id]
    if others.size:
        runner_up = float(others.min())
        if best_score > MARGIN_RATIO * runner_up:
            return None, best_score           # ambiguous -- not a real portrait
    return best_name, best_score


def scan_detailed(my_team='radiant', image=None):
    """Full diagnostic scan. Returns a dict:
      slots: 5 entries of {name, raw_name, score, crop (PIL image)}
             (name is None if empty/unmatched/rejected; raw_name is the
              pre-dedupe match, useful for debugging)
      notes: human-readable messages about anything unusual
      size:  (screen_w, screen_h)"""
    notes = []
    library = build_library()
    if library['mat'].shape[0] == 0:
        return {'slots': [], 'notes': ['Portrait library is empty -- '
                'portraits not downloaded yet (check internet).'], 'size': None}
    img = image or capture_screen()
    boxes = slot_boxes(img.width, img.height,
                       'right' if my_team != 'dire' else 'left')
    crops = [img.crop(b) for b in boxes]
    results = [match_slot(c, library) for c in crops]

    # A hero can't be picked twice: if two slots matched the same hero
    # (a garbage frame), keep only the more confident slot.
    best_for = {}
    for i, (name, score) in enumerate(results):
        if name and (name not in best_for or score < results[best_for[name]][1]):
            best_for[name] = i
    slots = []
    for i, (name, score) in enumerate(results):
        final = name if (name and best_for.get(name) == i) else None
        if name and final is None:
            notes.append(f'{name} matched in two slots -- '
                         f'kept the better one, rejected slot {i + 1}.')
        slots.append({'name': final, 'raw_name': name,
                      'score': score, 'crop': crops[i]})
    if all(s['name'] is None for s in slots):
        notes.append('No heroes recognized. If Dota was on screen, the crops '
                     'below show what was captured -- if they are not hero '
                     'portraits, the capture is seeing the wrong thing '
                     '(fullscreen mode / wrong monitor).')
    return {'slots': slots, 'notes': notes, 'size': (img.width, img.height)}


def scan(my_team='radiant', image=None):
    """Detect enemy picks. Returns a list of 5 entries: display name or None.
    Enemies are the right block when you're Radiant, the left when Dire."""
    detail = scan_detailed(my_team, image)
    if not detail['slots']:
        return [None] * 5
    return [s['name'] for s in detail['slots']]


# ── Test mode ────────────────────────────────────────────────
if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] != 'test':
        print(__doc__)
        sys.exit(0)

    download_portraits()

    img = None
    team = 'radiant'
    for arg in sys.argv[2:]:
        if arg in ('radiant', 'dire'):
            team = arg
        else:
            img = Image.open(arg).convert('RGB')
    if img is None:
        print('Capturing screen in 3 seconds -- switch to Dota...')
        import time as _t; _t.sleep(3)
        img = capture_screen()

    library = build_library()
    print(f'Library: {library["mat"].shape[0]} templates for '
          f'{len(library["names"])} heroes | screen {img.width}x{img.height} | team {team}')
    boxes = slot_boxes(img.width, img.height, 'right' if team != 'dire' else 'left')
    for i, box in enumerate(boxes):
        crop = img.crop(box)
        name, score = match_slot(crop, library)
        crop.save(os.path.join(_base_dir(), f'scan_slot_{i}.png'))
        print(f'  slot {i+1}: {name or "(empty / no match)"}  score={score:.0f}')
    print('Slot crops saved as scan_slot_0..4.png -- check they show the portraits.')