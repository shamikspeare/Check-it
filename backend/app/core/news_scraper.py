"""Finds news articles in the publishers' own sitemaps: the lists of links that news sites publish for search engines.

publishers.json holds the sites. It follows each site's robots.txt, says honestly that it is a bot, and leaves a site alone
for an hour when the site refuses it. Links are kept in memory only, so the next check is faster.
"""
import gzip
import json
import logging
import re
import statistics
import threading
import time
import zlib
from calendar import monthrange
from collections import OrderedDict, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from lxml import etree

from app.core import progress
from app.core.errors import UpstreamError
from app.core.news_clients import Article

BOT = "CheckItBot"
USUAL_PLACES = ["/news-sitemap.xml", "/sitemap-news.xml", "/sitemap_news.xml", "/sitemap.xml"]  # when robots.txt lists none
SEARCH_SECONDS = 20  # a search uses what it has by then; slow sites finish in the background for the next check
FRESH_DAYS = 2  # a news sitemap lists the last 2 days
MAX_FILES = 12  # sitemap files one site may download for recent news, and again for old news
MAX_DATED = 8  # of those, files picked by their date
MAX_PER_SITE, MAX_RESULTS = 10, 150
MAX_BYTES = 30 * 1024 * 1024
RECENT_TTL, OLD_TTL = 15 * 60, 24 * 3600  # seconds a file is kept in memory: today's news, everything else
MAX_CACHED_LINKS = 400_000  # about 150 MB
REFUSED = {401, 402, 403, 429}

log = logging.getLogger("uvicorn.error")  # shows up in the backend terminal
_http = httpx.Client(timeout=15, follow_redirects=True, limits=httpx.Limits(max_connections=200),
                     headers={"User-Agent": f"{BOT}/0.1 (news search for fact-checking)", "Accept-Language": "en"})

Link = tuple[str, str, str]  # (date or "", headline or "", address)
Days = tuple[date, date]  # first and last day


# ---------- dates in addresses ----------

MONTHS = "january february march april may june july august september october november december".split()
YEAR = r"(?<!\d)((?:19|20)\d\d)"
YMD = re.compile(YEAR + r"\D{0,5}(0[1-9]|1[0-2])\D{0,4}(0[1-9]|[12]\d|3[01])(?!\d)")  # 20240315, 2024/03/15, yyyy=2024&mm=03&dd=15
YM = re.compile(YEAR + r"(?:(0[1-9]|1[0-2])|\D{1,5}(0?[1-9]|1[0-2]))(?!\d)")  # 202403, 2024-3
MY = re.compile(r"(?<!\d)(0?[1-9]|1[0-2])[-_/]((?:19|20)\d\d)(?!\d)")  # march-2024, once the name is a number


def days_in(url: str) -> Days | None:
    """The day, month or year in a sitemap's address, as its first and last day."""
    parts = urlparse(url)
    text = f"{parts.path}?{parts.query}".lower()
    for number, name in enumerate(MONTHS, start=1):
        text = re.sub(rf"(?<![a-z])({name}|{name[:3]})(?![a-z])", f"{number:02}", text)
    if m := YMD.search(text):
        try:
            day = date(int(m[1]), int(m[2]), int(m[3]))
            return day, day
        except ValueError:  # such as February 30: not a day after all
            pass
    if m := YM.search(text):
        return month_days(int(m[1]), int(m[2] or m[3]))
    if m := MY.search(text):
        return month_days(int(m[2]), int(m[1]))
    if m := re.search(YEAR + r"(?!\d)", text):
        return date(int(m[1]), 1, 1), date(int(m[1]), 12, 31)
    return None


def month_days(year: int, month: int) -> Days:
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def link_day(link: Link) -> date | None:
    """The day an article came out. A date in the address wins, because the sitemap's date can be a later edit."""
    if m := re.search(r"/((?:19|20)\d\d)[/-](\d\d?)[/-](\d\d?)(?!\d)", link[2]):
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            pass
    try:
        return date.fromisoformat(link[0][:10])
    except ValueError:
        return None


# ---------- sitemap files ----------

@dataclass
class Sitemap:
    files: list[tuple[str, str]]  # more sitemaps: (date, address)
    links: list[Link]
    loaded: float


def in_english(title: str) -> bool:
    """False for headlines in another script, such as Telugu or Hindi."""
    letters = [c for c in title if c.isalpha()]
    return sum(c.isascii() for c in letters) >= len(letters) / 2


def parse_sitemap(data: bytes, base: str) -> Sitemap:
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True, recover=True, huge_tree=True))
    if root is None:
        raise ValueError("not XML")
    files, links = [], []
    for item in root.iter("{*}sitemap", "{*}url"):
        found = {}
        for e in item.iter("{*}loc", "{*}lastmod", "{*}publication_date", "{*}title", "{*}language"):
            found.setdefault(etree.QName(e).localname, (e.text or "").strip())  # the first of each: images have titles too
        if not found.get("loc"):
            continue
        url = urljoin(base, found["loc"])
        if etree.QName(item).localname == "sitemap":
            files.append((found.get("lastmod", ""), url))
        elif found.get("language", "en")[:2].lower() == "en" and in_english(found.get("title", "")):
            links.append((found.get("publication_date") or found.get("lastmod", ""), found.get("title", ""), url))
    return Sitemap(files, links, time.time())


_cache: OrderedDict[str, Sitemap] = OrderedDict()  # address -> file, the least recently used first
_cache_lock = threading.Lock()


def cached(url: str, max_age: float) -> Sitemap | None:
    with _cache_lock:
        s = _cache.get(url)
        if s is None or time.time() - s.loaded > max_age:
            return None
        _cache.move_to_end(url)
        return s


def remember(url: str, sitemap: Sitemap) -> None:
    with _cache_lock:
        _cache[url] = sitemap
        _cache.move_to_end(url)
        total = sum(len(s.links) + len(s.files) for s in _cache.values())
        while total > MAX_CACHED_LINKS and len(_cache) > 1:
            _, old = _cache.popitem(last=False)
            total -= len(old.links) + len(old.files)


# ---------- one publisher ----------

NOT_ARTICLES = re.compile(r"video|image|photo|author|(?<![a-z])tags?(?![a-z])|categor|topic|section|page-sitemap", re.I)
NOT_TODAY = re.compile(r"newsletter|curation|yesterday|podcast", re.I)
NEWS_FILE = re.compile(r"google[-_]?news|news[-_]?sitemap|sitemap[-_]?news", re.I)  # only the last 2 days


class Site:
    """One publisher: opens only what robots.txt allows, with a pause between requests."""

    def __init__(self, publisher: dict):
        self.name, self.home = publisher["name"], publisher["home"]
        self.has_recent, self.readable = publisher["recent"], publisher["articles"]
        self.recent_file: str | None = publisher["sitemap"]  # where today's links were found last time
        self.host = urlparse(self.home).hostname.removeprefix("www.")
        self.lock = threading.Lock()  # one search at a time, so the pause between requests holds
        self.pause_lock = threading.Lock()
        self.rules, self.rules_loaded, self.pause, self.next_request = RobotFileParser(), 0.0, 1.0, 0.0
        self.refused_until = 0.0
        self.problem = ""

    def get(self, url: str) -> httpx.Response:
        with self.pause_lock:
            time.sleep(max(0.0, self.next_request - time.time()))
            self.next_request = time.time() + self.pause
        r = _http.get(url)
        if len(r.content) > MAX_BYTES:
            raise ValueError("file too big")
        return r

    def list_file(self, url: str) -> httpx.Response:
        """robots.txt or a sitemap. A site that refuses these is left alone for an hour."""
        r = self.get(url)
        if r.status_code in REFUSED:
            self.refused_until = time.time() + 3600
        return r

    def load_rules(self) -> None:
        """Reads robots.txt once a day. Only a missing file (404) means there are no rules."""
        if time.time() - self.rules_loaded < OLD_TTL:
            return
        r = self.list_file(self.home + "/robots.txt")
        if r.status_code != 404:
            r.raise_for_status()
        rules = RobotFileParser()
        rules.parse([] if r.status_code == 404 else r.text.splitlines())
        self.rules, self.rules_loaded, self.pause = rules, time.time(), float(rules.crawl_delay(BOT) or 1)

    def allowed(self, url: str) -> bool:
        return self.rules.can_fetch(BOT, url)

    def page(self, url: str) -> bytes | None:
        """An article's HTML, or None when the site doesn't let us read it (the source is then marked headline only)."""
        if not self.readable:
            return None
        try:
            self.load_rules()
            if not self.allowed(url):
                return None
            r = self.get(url)
            r.raise_for_status()
            return r.content
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as e:
            log.info("Scraper: couldn't read %s (%s)", url, reason(e))
            return None


class Search:
    """One search at one site. What it finds is in self.links, also when time runs out halfway."""

    def __init__(self, site: Site, days: Days | None, deadline: float):
        self.site, self.days, self.deadline = site, days, deadline
        self.links: list[Link] = []
        self.downloads = 0
        self.seen: set[str] = set()  # files already looked at for recent links
        self.kept: set[str] = set()  # numbered files whose links were already kept
        self.done = False

    def run(self) -> None:
        site = self.site
        with site.lock:
            if time.time() < site.refused_until or time.time() > self.deadline:
                return
            site.problem = ""
            try:
                site.load_rules()
                listed = site.rules.site_maps() or [site.home + p for p in USUAL_PLACES]
                if site.has_recent:
                    self.find_recent(listed)
                if self.days:
                    self.find_old(listed)
            except (httpx.HTTPError, httpx.InvalidURL, ValueError) as e:
                site.problem = reason(e)
            self.done = time.time() <= self.deadline

    def read(self, url: str, max_age: float) -> Sitemap | None:
        """A sitemap from memory or from the site. None when it can't be opened or this search has used up its files or time."""
        site = self.site
        if s := cached(url, max_age):
            return s
        if (self.downloads >= MAX_FILES or time.time() > self.deadline or time.time() < site.refused_until
                or not site.allowed(url)):
            return None
        self.downloads += 1
        try:
            r = site.list_file(url)
            r.raise_for_status()
            sitemap = parse_sitemap(r.content, url)
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, etree.XMLSyntaxError, OSError, EOFError, zlib.error) as e:
            site.problem = reason(e)
            return None
        remember(url, sitemap)
        return sitemap

    # ---------- the last 2 days ----------

    def find_recent(self, listed: list[str]) -> None:
        """Opens the file that worked last time, else the likeliest sitemaps first, until one is fresh."""
        site = self.site
        oldest = datetime.now(UTC).date() - timedelta(days=FRESH_DAYS)
        todo = [("", u) for u in listed]
        if site.recent_file:
            todo.append(("9", site.recent_file))  # sorts before the others
        while todo:
            todo.sort(key=lambda f: f[0], reverse=True)  # newest first
            todo.sort(key=lambda f: self.rank(f[1]))
            _, url = todo.pop(0)
            if url in self.seen:
                continue
            self.seen.add(url)
            sitemap = self.read(url, RECENT_TTL)
            if sitemap is None:
                if time.time() > self.deadline or self.downloads >= MAX_FILES:
                    return
                continue
            fresh = [link for link in sitemap.links if (day := link_day(link)) and day >= oldest]
            if fresh:
                site.recent_file = url if self.rank(url) < 3 and not days_in(url) else None  # a dated file is old news tomorrow
                site.problem = ""
                self.links += fresh
                return
            todo += sitemap.files
        site.problem = site.problem or "no recent links found"

    def rank(self, url: str) -> int:
        """Which sitemap to try first for today's news: the one that worked, news files, the rest, lists of other things."""
        path = urlparse(url).path
        if url == self.site.recent_file:
            return 0
        if NOT_ARTICLES.search(path) or NOT_TODAY.search(path):
            return 3
        return 1 if "news" in path.lower() else 2

    # ---------- older news ----------

    def find_old(self, listed: list[str]) -> None:
        """Files with the right date in their address, else a binary search in the files that are only numbered."""
        self.numbered: dict[str, dict[int, str]] = defaultdict(dict)  # address without its number -> number -> address
        before, self.downloads = len(self.links), 0
        self.open_dated(listed)
        if len(self.links) == before:
            self.open_numbered()

    def open_dated(self, urls: list[str]) -> None:
        first, last = self.days
        dated, plain = [], []
        for url in urls:
            path = urlparse(url).path
            if NOT_ARTICLES.search(path) or NEWS_FILE.search(path):
                continue
            covers = days_in(url)
            if covers:
                if covers[0] <= last and covers[1] >= first:
                    dated.append((covers, url))
            elif number := re.search(r"(\d+)\D*$", url.removeprefix(self.site.home)):
                self.numbered[re.sub(r"\d+(\D*)$", r"#\1", url)][int(number[1])] = url
            else:
                plain.append(url)
        dated.sort()
        if len(dated) > MAX_DATED:  # spread over the whole period
            dated = [dated[round(i * (len(dated) - 1) / (MAX_DATED - 1))] for i in range(MAX_DATED)]
        for covers, url in dated:
            self.open_old(url, covers)
        for url in plain:
            self.open_old(url, None)

    def open_old(self, url: str, covers: Days | None) -> None:
        sitemap = self.read(url, OLD_TTL)
        if sitemap is None:
            return
        self.keep(sitemap.links, covers)
        self.open_dated([u for _, u in sitemap.files if u != url])

    def keep(self, links: list[Link], covers: Days | None) -> None:
        """Links from the wanted days. In a file named after a day or month, a link with no date or with a date outside
        that file is kept without its date: it was edited later, and the article itself will tell the real one."""
        first, last = self.days
        by_month = covers is not None and (covers[1] - covers[0]).days <= 31
        for link in links:
            day = link_day(link)
            if day and first <= day <= last:
                self.links.append(link)
            elif by_month and (day is None or not covers[0] <= day <= covers[1]):
                self.links.append(("", link[1], link[2]))

    def open_numbered(self) -> None:
        """Binary search in the longest numbered series: open the middle file, look at its dates, go left or right."""
        series = max(self.numbered.values(), key=len, default={})
        urls = [series[n] for n in sorted(series)]
        if not urls:
            return
        first, last = self.days
        start, end = self.middle_day(urls[0]), self.middle_day(urls[-1])
        if not start or not end:
            return
        low, high = 0, len(urls) - 1
        while low <= high:
            mid = (low + high) // 2
            day = self.middle_day(urls[mid])
            if not day:
                return
            if first <= day <= last:
                for near in (mid - 1, mid + 1):  # the days can spill into the files beside it
                    if 0 <= near < len(urls):
                        self.middle_day(urls[near])
                return
            if (day < first) == (start <= end):  # numbers can run from old to new or from new to old
                low = mid + 1
            else:
                high = mid - 1

    def middle_day(self, url: str) -> date | None:
        sitemap = self.read(url, OLD_TTL)
        if sitemap is None:
            return None
        if url not in self.kept:
            self.kept.add(url)
            self.keep(sitemap.links, None)
        days = sorted(d for link in sitemap.links if (d := link_day(link)))
        return statistics.median_low(days) if days else None


def reason(e: Exception) -> str:
    if isinstance(e, httpx.HTTPStatusError):
        return f"HTTP {e.response.status_code}"
    return str(e) if type(e) is ValueError else type(e).__name__


# ---------- matching links with a story ----------

NOT_A_STORY = re.compile(r"/(?:videos?|photos?|photo-gallery|galler(?:y|ies)|pictures|web-stories|webstories|podcasts?|podcast-episode|audio)/", re.I)


def stem(word: str) -> str:
    """resigned, resigns and resigning -> resign"""
    for end in ("ing", "ed", "es", "s"):
        if word.endswith(end) and len(word) - len(end) >= 3:
            return word[:-len(end)]
    return word


def stems(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[^\W_]+", re.sub(r"['\u2019]s\b", "", text.lower()))]


def slug_words(url: str) -> str:
    """The headline as it is written in the address: /news/2-dead-as-bridge-falls-1234567.html -> "2 dead as bridge falls". "" when there are too few words."""
    parts = unquote(urlparse(url).path).split("/")
    slug = max(parts, key=lambda p: p.count("-") + p.count("_"))
    words = [w for w in re.split(r"[-_.]+", slug) if re.fullmatch(r"[^\W\d]+|\d{1,4}", w) and w not in ("html", "htm", "cms", "amp")]
    while words and len(words[-1]) == 1:  # what is left of an article number, such as "c-14092939"
        words.pop()
    return " ".join(words) if len(words) >= 4 else ""


class Story:
    """The names and words a story's headlines use."""

    def __init__(self, names: list[str], words: list[str]):
        self.names = [n for name in names if (n := stems(name))]
        self.words = {w for word in words for w in stems(word)}
        self.keys = {t for n in self.names for t in n if len(t) >= 3} or {t for n in self.names for t in n}

    def score(self, text: str) -> int:
        """0 = another story. A full name counts 2, part of one ("Modi") counts 1 and only together with a word for what happened."""
        found = set(stems(text))
        names = sum(2 if all(t in found for t in n) else 1 if any(len(t) >= 4 and t in found for t in n) else 0 for n in self.names)
        full = any(all(t in found for t in n) for n in self.names)
        words = len(self.words & found)
        return names + min(words, 3) if full or (names and words) else 0

    def best(self, links: list[Link]) -> list[tuple[int, str, Link]]:
        """(score, headline, link) of the links about the story, best first."""
        out = []
        for link in links:
            text = f"{link[1]} {link[2]}".lower()
            if not any(k in text for k in self.keys) or NOT_A_STORY.search(link[2]):  # quick look first: months have 40,000 links
                continue
            headline = link[1] or slug_words(link[2])
            if headline and (score := self.score(f"{headline} {slug_words(link[2])}")):
                out.append((score, headline, link))
        return sorted(out, key=lambda x: -x[0])[:MAX_PER_SITE]


# ---------- the search ----------

def load_sites() -> dict[str, Site]:
    rows = json.loads(Path(__file__).with_name("publishers.json").read_text(encoding="utf-8"))
    return {row["name"]: Site(row) for row in rows}


SITES = load_sites()
_pool = ThreadPoolExecutor(2 * len(SITES), thread_name_prefix="scraper")


def search(names: list[str], words: list[str], days: Days | None = None) -> list[Article]:
    """Articles whose headline fits the story, best matches first, from all publishers at once.
    Always looks at the last 2 days; days adds an older period."""
    started, story = time.time(), Story(names, words)
    searches = [Search(site, days, started + SEARCH_SECONDS) for site in SITES.values() if site.has_recent or days]
    jobs = [_pool.submit(s.run) for s in searches]
    progress.count("Searching news sites", 0, len(jobs))
    finished, waiting = set(), set(jobs)
    while waiting and (left := started + SEARCH_SECONDS - time.time()) > 0:
        done, waiting = wait(waiting, timeout=min(left, 1), return_when=FIRST_COMPLETED)  # at least once a second, to notice a cancel
        finished |= done
        progress.count("Searching news sites", len(finished), len(jobs))
    for job in finished:
        job.result()  # a bug in here must not pass as "no news found"

    found, urls = [], set()
    for s in searches:
        for score, headline, link in story.best(list(s.links)):
            if link[2] not in urls:
                urls.add(link[2])
                day = link_day(link)
                found.append((score, Article(outlet=s.site.name, title=headline, description=None, url=link[2],
                                             published_at=day.isoformat() if day else None)))
    answered = sum(bool(s.links) for s in searches)
    log.info("Scraper: %d of %d sites had links%s, %d fit the story, %.1f seconds", answered, len(searches),
             f" (last 2 days and {days[0]} to {days[1]})" if days else " (last 2 days)", len(found), time.time() - started)
    if problems := [f"{s.site.name}: {s.site.problem or ('refused us' if time.time() < s.site.refused_until else 'too slow or empty')}"
                    for s in searches if not s.links]:
        log.info("Scraper: nothing from %s", "; ".join(problems))
    if not answered:
        raise UpstreamError("None of the news sites could be reached")
    found.sort(key=lambda x: -x[0])
    return [a for _, a in found[:MAX_RESULTS]]


def read_page(article: Article) -> bytes | None:
    """The HTML of an article that search() found."""
    return SITES[article.outlet].page(article.url)


def site_at(url: str) -> Site | None:
    """The publisher with this web address, if it is one of ours."""
    host = (urlparse(url).hostname or "").removeprefix("www.")
    return next((s for s in SITES.values() if host == s.host or host.endswith("." + s.host)), None)
