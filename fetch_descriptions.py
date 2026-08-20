#!/usr/bin/env python3
import argparse
import csv
import random
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from scraper import fetch_description, is_logged_in

FIELDNAMES = ["title", "price", "location", "matches", "url", "description"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--urls-file", required=True)
    ap.add_argument("--shard-index", type=int, default=0)
    ap.add_argument("--shard-count", type=int, default=1)
    ap.add_argument("--profile-dir", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()

    rows = list(csv.DictReader(open(args.urls_file, encoding="utf-8")))
    mine = rows[args.shard_index :: args.shard_count]
    print(f"shard {args.shard_index}/{args.shard_count}: {len(mine)} of {len(rows)} listings", flush=True)

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            args.profile_dir,
            headless=args.headless,
            viewport={"width": 1280, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        page = context.pages[0] if context.pages else context.new_page()

        page.goto("https://www.facebook.com/marketplace", wait_until="domcontentloaded")
        if not is_logged_in(context):
            print(f"shard {args.shard_index}: NOT LOGGED IN — aborting", flush=True)
            context.close()
            return

        for i, row in enumerate(mine, 1):
            try:
                row["description"] = fetch_description(page, row["url"])
            except Exception as e:
                print(f"shard {args.shard_index}: error on {row['url']}: {e}", flush=True)
                row["description"] = ""
            row.setdefault("matches", "")
            if i % 10 == 0 or i == len(mine):
                print(f"shard {args.shard_index}: {i}/{len(mine)}", flush=True)
            time.sleep(random.uniform(0.4, 1.0))

        context.close()

    with open(args.output, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
        w.writeheader()
        w.writerows(mine)
    print(f"shard {args.shard_index}: wrote {len(mine)} rows to {args.output}", flush=True)


if __name__ == "__main__":
    main()
