#!/usr/bin/env python3
import argparse
import csv
import random
import re
import time
from pathlib import Path
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

DEFAULT_PROFILE_DIR = Path(__file__).parent / ".fb_profile"
MARKETPLACE_URL = "https://www.facebook.com/marketplace"
PRICE_RE = re.compile(r"^(?:[A-Za-z]{0,3}\s?[$€£]\s?\d[\d,.]*|free)$", re.IGNORECASE)


def _single_size_pattern(term: str) -> str:
    term = term.strip()
    m = re.match(r"^([a-zA-Z]+)\s*-?\s*(\d+)$", term)
    if m:
        letters, digits = m.groups()
        return rf"\b{re.escape(letters)}\W?{re.escape(digits)}\b"
    if re.match(r"^\d+$", term):
        return rf"(?<!\d){re.escape(term)}(?!\d)"
    return rf"\b{re.escape(term)}\b"


def build_size_pattern(size_arg: str) -> re.Pattern:
    terms = [t for t in size_arg.split(",") if t.strip()]
    combined = "|".join(f"(?:{_single_size_pattern(t)})" for t in terms)
    return re.compile(combined, re.IGNORECASE)


def normalize(text: str) -> str:
    return re.sub(r"[\s-]+", "", text.lower())


def query_matches(query: str, text: str) -> bool:
    return normalize(query) in normalize(text)


def is_logged_in(context) -> bool:
    cookies = context.cookies("https://www.facebook.com")
    return any(c["name"] == "c_user" for c in cookies)


def parse_card_text(text: str):
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    idx = 0
    while idx < len(lines) and PRICE_RE.match(lines[idx]):
        idx += 1
    price = lines[0] if idx > 0 else ""
    title = lines[idx] if idx < len(lines) else ""
    location = lines[idx + 1] if idx + 1 < len(lines) else ""
    return title, price, location


def collect_listings(page, max_listings: int):
    seen = {}
    stagnant_rounds = 0
    last_count = 0
    scroll_cap = max(40, max_listings * 2)

    for _ in range(scroll_cap):
        anchors = page.query_selector_all('a[href*="/marketplace/item/"]')
        for a in anchors:
            href = a.get_attribute("href") or ""
            if "/marketplace/item/" not in href:
                continue
            url = href.split("?")[0]
            if not url.startswith("http"):
                url = "https://www.facebook.com" + url
            if url in seen:
                continue
            title, price, location = parse_card_text(a.inner_text())
            if not title:
                continue
            seen[url] = {"url": url, "title": title, "price": price, "location": location}

        if len(seen) >= max_listings:
            break
        if len(seen) == last_count:
            stagnant_rounds += 1
            if stagnant_rounds >= 6:
                break
        else:
            stagnant_rounds = 0
        last_count = len(seen)

        page.mouse.wheel(0, 2500)
        page.wait_for_timeout(random.randint(800, 1500))

    return list(seen.values())[:max_listings]


def extract_description(body_text: str) -> str:
    lines = body_text.split("\n")
    try:
        idx = lines.index("Details")
    except ValueError:
        return ""
    i = idx + 1
    if i < len(lines) and lines[i].strip() == "Condition":
        i += 2
    desc_lines = []
    while i < len(lines):
        line = lines[i]
        if "Location is approximate" in line or line.strip() == "Seller information":
            break
        desc_lines.append(line)
        i += 1
    return "\n".join(desc_lines).strip()


def fetch_description(page, url: str) -> str:
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=20000)
        page.wait_for_timeout(random.randint(1200, 2000))
        try:
            page.get_by_text("See more", exact=False).first.click(timeout=1500)
            page.wait_for_timeout(300)
        except Exception:
            pass
        return extract_description(page.inner_text("body"))
    except PWTimeout:
        return ""


def main():
    parser = argparse.ArgumentParser(description="Scrape and filter Facebook Marketplace listings.")
    parser.add_argument("--query", required=True, help='Search term, e.g. "stumpjumper"')
    parser.add_argument("--size", default=None,
                         help='Size/keyword to filter for. Comma-separate to match any of several, '
                              'e.g. "58,XL,Extra Large". Omit to keep every listing (no filtering).')
    parser.add_argument("--max-listings", type=int, default=40)
    parser.add_argument("--radius", type=int, default=None,
                         help="Search radius from your Marketplace location, in the unit your account uses (km on this account)")
    parser.add_argument("--location", default=None,
                         help='Marketplace city to search from, as it appears in Facebook URLs, '
                              'e.g. "toronto". Defaults to your account location.')
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--skip-description", action="store_true",
                         help="Only check titles, don't visit each listing page (faster, less accurate)")
    parser.add_argument("--strict-query", action="store_true",
                         help="Also require the search query text to appear in the listing "
                              "(useful for a specific model name like 'stumpjumper' that other "
                              "products' size codes can collide with, e.g. 'Cervelo S5'; skip "
                              "this for generic category queries like 'road bike')")
    parser.add_argument("--profile-dir", default=str(DEFAULT_PROFILE_DIR))
    parser.add_argument("--output", default="listings.csv")
    args = parser.parse_args()

    pattern = build_size_pattern(args.size) if args.size else None
    profile_dir = Path(args.profile_dir)
    profile_dir.mkdir(exist_ok=True)

    base = MARKETPLACE_URL
    if args.location:
        base = f"{MARKETPLACE_URL}/{quote_plus(args.location)}"
    search_url = f"{base}/search/?query={quote_plus(args.query)}&exact=false"
    if args.radius is not None:
        search_url += f"&radius={args.radius}"

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            str(profile_dir),
            headless=args.headless,
            viewport={"width": 1280, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        page = context.pages[0] if context.pages else context.new_page()

        page.goto(MARKETPLACE_URL, wait_until="domcontentloaded")
        if not is_logged_in(context):
            print("Not logged in. Log into Facebook in the opened browser window...")
            waited = 0
            while not is_logged_in(context) and waited < 600:
                page.wait_for_timeout(2000)
                waited += 2
            if not is_logged_in(context):
                print("Still not logged in after 10 minutes, giving up.")
                context.close()
                return
            print("Logged in, continuing...")
            page.goto(MARKETPLACE_URL, wait_until="domcontentloaded")

        print(f"Searching Marketplace for '{args.query}'...")
        page.goto(search_url, wait_until="domcontentloaded")
        page.wait_for_timeout(2000)

        listings = collect_listings(page, args.max_listings)
        if pattern is None:
            print(f"Found {len(listings)} listings, reading descriptions...")
        else:
            print(f"Found {len(listings)} listings, checking for '{args.size}'...")

        for i, listing in enumerate(listings, 1):
            combined = listing["title"]
            if not args.skip_description:
                print(f"  [{i}/{len(listings)}] checking {listing['title'][:50]}")
                listing["description"] = fetch_description(page, listing["url"])
                combined += " " + listing["description"]
                time.sleep(random.uniform(0.5, 1.2))
            else:
                listing["description"] = ""
            if pattern is None:
                listing["matches"] = ""
            else:
                listing["matches"] = bool(pattern.search(combined)) and (
                    not args.strict_query or query_matches(args.query, combined)
                )

        context.close()

    matches = [l for l in listings if l["matches"]]
    if pattern is not None:
        print(f"\n{len(matches)} of {len(listings)} listings mention '{args.size}':\n")
        for l in matches:
            print(f"  {l['title']}  {l['price']}  -  {l['url']}")

    out_path = Path(args.output)
    fieldnames = ["title", "price", "location", "matches", "url", "description"]

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(listings)
    print(f"\nFull results written to {out_path}")

    if pattern is not None:
        matches_path = out_path.parent / f"{out_path.stem}_matches{out_path.suffix}"
        with open(matches_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(matches)
        print(f"Matches only written to {matches_path}")


if __name__ == "__main__":
    main()
