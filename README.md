# Carry-Picker

A desktop tool for picking carries in Dota 2 ranked All Pick. It reads the enemy draft off the screen, looks up matchup data scraped from Dotabuff, and ranks your heroes by how well they do into that lineup.

Built for personal use at 2560×1440 in borderless window mode.

## Why screen reading

Valve's Game State Integration does not expose enemy draft data in ranked All Pick. The draft object is empty during hero selection, so there is no API to read from. Reading the portraits off the screen is the only approach that works, which is what drove most of the design here.

## How it works

The app is two Python files:

- **`carrypicker.py`** — the tkinter UI and the scoring logic. Sidebar roster with Favourites / All / Carry / Mid / Offlane / Support tabs and search, star toggles for favourites, five enemy pick boxes, and a ranked results table.
- **`screen_reader.py`** — screen capture and hero detection. Grabs the draft area with `mss`, then does contrast-normalised template matching against Dota 2 CDN portrait art.

Matchup data comes from Dotabuff, scraped with `curl_cffi` (to get past Cloudflare) and parsed with BeautifulSoup. Everything is cached in `heroes.json`, which also stores your favourites. On startup the app only fetches data for favourites that are missing it, rather than refreshing the whole roster.

Enemy picks can be typed instead of scanned. The input boxes accept shorthand — acronyms, common nicknames, and prefix matching, around 30 aliases plus fuzzy fallback.

### Hero detection

Template matching runs a small grid search over zoom levels and centre offsets, because portrait framing is not consistent between the draft UI and the CDN source art. The match threshold is `0.70`, calibrated against real screenshots: genuine portraits scored 0.11–0.39, while false positives (rank medals, dashboard chrome) came in at 0.84 and above. That gap is wide enough to separate cleanly.

When a slot gets misidentified, the debug window lets you correct it. The confirmed crop is written to a local `learned/` folder, which is checked alongside the CDN templates on subsequent scans. This handles edge cases without having to loosen the threshold.

## Setup

Requires Python 3.10+ on Windows.

```
pip install -r requirements.txt
python carrypicker.py
```

Dependencies: `mss`, `numpy`, `Pillow`, `curl_cffi`, `beautifulsoup4`. tkinter ships with Python.

Portrait art and the `learned/` folder are not committed — portraits are downloaded on first run, and learned templates are specific to one display setup.

## Notes

- Capture regions are stored as fractions of screen size, so other **16:9** resolutions should work — though the match scores were calibrated at 2560×1440 and are worth checking in the debug window. Non-16:9 (ultrawide, 16:10) will need the values in `LAYOUT` remeasured.
- Run Dota in borderless window mode. Exclusive fullscreen can produce black captures.
- Scores are advantage percentages. Negative means the matchup is bad for your hero. Mirror matchups score 0.00%.
- A badge in the UI shows whether Dota is running, refreshed every 30 seconds.
