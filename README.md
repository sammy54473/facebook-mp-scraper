# Facebook Marketplace Scraper

Searches Marketplace for a query, opens each listing to read its real
description, and filters down to the ones that actually mention a specific
size (e.g. `S5`) instead of just the product name.

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

## First run (one-time login)

```bash
python scraper.py --query "stumpjumper" --size S5
```

A real Chromium window will open. Log into Facebook in that window — the
script polls for the actual Facebook session cookie and continues
automatically once you're logged in (no need to touch the terminal). Your
session is saved in `.fb_profile/`, so future runs won't ask you to log in
again (until Facebook logs the session out on its own).

## Usage

```bash
python scraper.py --query "stumpjumper" --size S5 --max-listings 250 --radius 500
```

Outputs two CSV files:
- `listings.csv` — every listing found, with a `matches` column
- `listings_matches.csv` — only the ones matching your size

### Options

| Flag | Default | Description |
|---|---|---|
| `--query` | required | Search term, e.g. `"stumpjumper"` |
| `--size` | required | Size/keyword to filter for, e.g. `S5`, `Large`, `54cm` |
| `--max-listings` | `40` | Max listings to collect from search results |
| `--radius` | account default | Search radius from your Marketplace location, in whatever unit your account uses (km on a Canadian account) |
| `--headless` | off | Run without a visible browser window (only works after you've logged in once) |
| `--skip-description` | off | Only check titles (faster, misses sizes that are only in the description) |
| `--output` | `listings.csv` | Output CSV path |
| `--profile-dir` | `.fb_profile` | Where the logged-in browser session is stored |

Larger `--max-listings` runs take proportionally longer, since each listing
is opened individually to read its full description (roughly 1–2 seconds
per listing once warmed up, sometimes much slower if Facebook throttles
automated navigation — a 250-listing run can take anywhere from ~10 minutes
to well over an hour).

## How the size filter works

Facebook titles rarely include the frame size, so this script visits each
listing page and reads its full description text, then matches your size as
a whole word (`\bS5\b`-style) so `S5` won't false-positive on `S550` or `S50`.

## Notes

- This automates your own logged-in browser session against a site that
  prohibits scraping in its Terms of Service. Occasional personal-use runs
  like this are low-risk, but don't run it on a loop or at high volume —
  that's what gets accounts flagged.
- Frame size that's *only* visible in a photo (e.g. a sticker on the frame)
  won't be caught by text matching — that would need OCR, which isn't
  implemented here.
