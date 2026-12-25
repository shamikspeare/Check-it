"""Tests every publisher in app/core/publishers.json with the app's own scraper, and saves where each one lists today's news.

Run from backend/:   python scripts/build_publishers.py
Look for old news:   python scripts/build_publishers.py --month 2024-03 --find "baltimore bridge" "electoral bond"

Run it again when you add a publisher (copy a line in publishers.json and leave "sitemap" null) or when one stops working.
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so that "app" is found

import trafilatura  # noqa: E402

from app.core import news_scraper as scraper  # noqa: E402

PUBLISHERS = Path(scraper.__file__).with_name("publishers.json")
SECONDS = 90  # per site; the app itself waits 20


def test(site: scraper.Site, days: scraper.Days | None) -> tuple[scraper.Search, int, float]:
    """(the search, characters of text in one article, seconds the search took)"""
    started = time.time()
    s = scraper.Search(site, days, started + SECONDS)
    s.run()
    seconds, text = time.time() - started, ""
    if site.readable:
        for link in [x for x in s.links if not scraper.NOT_A_STORY.search(x[2])][:4]:
            html = site.page(link[2])
            text = (trafilatura.extract(html) if html else None) or ""
            if len(text) >= 500:
                break
    return s, len(text), seconds


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--month", help="also look for old news from this month, such as 2024-03")
    args.add_argument("--find", nargs="+", default=[], help='names to look for, such as "baltimore bridge"')
    args = args.parse_args()
    days = scraper.month_days(*map(int, args.month.split("-"))) if args.month else None

    sites = list(scraper.SITES.values())
    print(f"Testing {len(sites)} publishers. This takes a minute or two.\n")
    with ThreadPoolExecutor(len(sites)) as pool:
        results = list(pool.map(lambda site: test(site, days), sites))

    print(f"{'':6}{'Publisher':21}{'Links':>7}{'Text':>7}{'Secs':>7}  Problem")
    good = 0
    for site, (s, text, seconds) in zip(sites, results):
        ok = bool(s.links) and (text >= 500 or not site.readable)
        good += ok
        problem = "" if ok else site.problem or ("no readable text" if s.links else "no links found")
        print(f"{'OK' if ok else 'NO':6}{site.name:21}{len(s.links):>7}{text:>7}{seconds:>7.1f}  {problem}")
    print(f"\n{good} of {len(sites)} publishers work.")

    for name in args.find:
        story = scraper.Story([name], [])
        found = [(site.name, story.best(s.links)) for site, (s, _, _) in zip(sites, results)]
        print(f"\n{name}: found at {sum(bool(b) for _, b in found)} publishers")
        for outlet, best in found:
            for _, headline, link in best[:1]:
                print(f"  {outlet}: {headline}  {link[2]}")

    rows = json.loads(PUBLISHERS.read_text(encoding="utf-8"))
    for row in rows:
        row["sitemap"] = scraper.SITES[row["name"]].recent_file
    PUBLISHERS.write_text("[\n" + ",\n".join("  " + json.dumps(row) for row in rows) + "\n]\n", encoding="utf-8")
    print(f"\nSaved the sitemap addresses in {PUBLISHERS.name}.")


if __name__ == "__main__":
    main()
