"""Checks a claim against news articles, and returns the result.

Guardrail: when Groq judges an article, or picks a line for the timeline, it only answers with sentence numbers. Code copies the
sentence with that number from the article, so an invented quote can't get in. Code also calculates every score.
"""
import asyncio
import calendar
import logging
import re
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlparse

import torch
import trafilatura
from scipy.stats import beta
from sentence_transformers import util

from app.core import groq_client, ml, news_clients, news_scraper, progress
from app.core.errors import InvalidInputError, UpstreamError
from app.core.news_clients import Article
from app.features.checks import prompts

log = logging.getLogger("uvicorn.error")  # shows up in the backend terminal

def outlet_key(name: str) -> str:
    """'ABC News (Online)' / 'Abcnews.com' -> 'abcnews'"""
    name = re.sub(r"\(.*?\)", "", name.lower()).replace(".com", "")
    return re.sub(r"[^a-z0-9]", "", name)


# ---------- publisher weights: how much one outlet's vote counts ----------

HIGH, LOW = 1.3, 0.4
WEIGHTS = {
    "reuters.com": HIGH, "apnews.com": HIGH, "afp.com": HIGH,
    "bbc.com": HIGH, "bbc.co.uk": HIGH, "npr.org": HIGH, "pbs.org": HIGH,
    "rt.com": LOW, "rt-english.com": LOW, "sputnikglobe.com": LOW,
    "globaltimes.cn": LOW, "cgtn.com": LOW, "presstv.ir": LOW,
    "infowars.com": LOW, "naturalnews.com": LOW,
}


def weight(article: Article) -> float:
    domain = urlparse(article.url).netloc.lower().removeprefix("www.")
    return WEIGHTS.get(domain, 1.0)


# ---------- retrieval ----------

MIN_POOL = 6  # with fewer articles than this, search a longer period
MAX_CANDIDATES = 15  # headlines Groq reads to pick the ones about the same story
BACK_DAYS = 30  # how far back to look when the date isn't known


def query_text(terms: prompts.SearchTerms) -> str:
    """The search as one line. It is saved with the result, and Recheck searches with it again."""
    def quoted(items: list[str]) -> str:
        cleaned = [re.sub(r'["()]', "", t).strip()[:45] for t in items]
        return " OR ".join(f'"{t}"' for t in dict.fromkeys(cleaned) if t)

    names, words = quoted(terms.must[:2] + terms.also[:3]), quoted(terms.words[:4])
    if not names:
        raise UpstreamError("Groq gave no names to search for")
    return f"{names} AND ({words})" if words else names


def read_query(query: str) -> tuple[list[str], list[str]]:
    """(names, words) from a query_text line. Also reads the lines saved when the app still used NewsAPI."""
    names, _, words = query.partition("(")
    return re.findall(r'"([^"]+)"', names), re.findall(r'"([^"]+)"', words)


def story_periods(when: str, today: date) -> list[tuple[date, date] | None]:
    """The periods to search, one after the other, until there are enough articles. None = only the last 2 days."""
    unknown = [None, (today - timedelta(days=BACK_DAYS), today)]
    if m := re.fullmatch(r"(\d{4})-(\d\d)", when):
        when = f"{when}-01"
    try:
        first = date.fromisoformat(when)
    except ValueError:
        return unknown
    if first > today:
        return unknown
    last = first + timedelta(days=30 if m else 5)  # reports follow an event for days
    near = (first - timedelta(days=1), min(last, today))
    wide = (first - timedelta(days=BACK_DAYS), min(last + timedelta(days=BACK_DAYS), today))
    return [near, wide]


def is_within(a: Article, days: tuple[date, date] | None) -> bool:
    """An article without a date counts: the scraper only returns one from a sitemap of the right month."""
    return days is None or not a.published_at or days[0] <= date.fromisoformat(a.published_at[:10]) <= days[1]


def search_periods(query: str, periods: list[tuple[date, date] | None]) -> list[Article]:
    """Searches one period after the other, until one gives enough articles of its own. Every search also returns the last 2 days,
    and those must not count: a story from 2024 would stop at a few reports from this week."""
    names, words = read_query(query)
    found = {}
    for days in periods:
        found |= {a.url: a for a in news_scraper.search(names, words, days) if a.url not in found}
        if sum(is_within(a, days) for a in found.values()) >= MIN_POOL:
            break
    return list(found.values())


def search_story(terms: prompts.SearchTerms, published: str | None = None) -> tuple[str, list[Article]]:
    """(the search as one line, everything found). published: the article's own date, for links."""
    query = query_text(terms)
    when = published or terms.when.strip()
    log.info("Search: %s, date: %s", query, when or "unknown")
    return query, search_periods(query, story_periods(when, datetime.now(UTC).date()))


def excerpt(a: Article) -> str:
    return f"{a.title}. {(a.description or '')[:250]}"


def closest_first(articles: list[Article], text: str) -> list[Article]:
    """Sorted by how close the headline and description are in meaning to the text."""
    if not articles:
        return []
    emb = ml.get().emb
    sims = util.cos_sim(emb.encode(text, convert_to_tensor=True),
                        emb.encode([excerpt(a) for a in articles], convert_to_tensor=True))[0]
    return [articles[i] for i in sims.argsort(descending=True).tolist()]


def same_story(articles: list[Article], text: str, context: str | None = None, old: bool = False) -> list[Article]:
    """Only the articles about the same event as the text. MiniLM can't decide this: two different murders look alike to it.
    old: also what followed from the event, such as the trial."""
    if not articles:
        return []
    progress.step("Picking the articles about this story")
    items = "\n".join(f"[{i}] {(a.published_at or '')[:10]} {excerpt(a)}" for i, a in enumerate(articles, start=1))
    reply = groq_client.ask_json(prompts.SAME_STORY + (prompts.FOLLOW_UPS if old else ""), f"CLAIM: {text}\n\nCONTEXT: {(context or '(none)')[:3000]}\n\nITEMS:\n{items}",
                                 prompts.SameStoryReply, temperature=0)
    bad = [n for n in reply.same if not 1 <= n <= len(articles)]
    if bad:
        raise UpstreamError(f"Groq picked article numbers that don't exist: {bad}")
    log.info("Same-story check: kept %d of %d articles", len(set(reply.same)), len(articles))
    return [articles[n - 1] for n in sorted(set(reply.same))]


MAX_SOURCES = 6
MAX_DOWNLOADS = 10  # a few more, because some are copies of each other and some sites block downloads


def find_articles(pool: list[Article], text: str, context: str | None) -> list[Article]:
    """Articles about the same story, from different outlets. pool: the closest in meaning first."""
    return different_outlets(same_story(pick_articles(pool, k=MAX_CANDIDATES), text, context), MAX_DOWNLOADS)


MIN_SAME = 4  # with fewer articles about the story, look further back


def find_recent_story(pool: list[Article], query: str, when: str, text: str, context: str | None) -> tuple[list[Article], list[Article]]:
    """(everything found, the articles about the story). Without a date the search stops at the last 2 days when it finds enough there,
    but a big name is in the news every day: if few of those are about the story, the last 30 days are searched too."""
    found = find_articles(pool, text, context)
    if len(found) >= MIN_SAME or when:
        return pool, found
    today = datetime.now(UTC).date()
    read = {a.url for a in pick_articles(pool, k=MAX_CANDIDATES)}
    more = closest_first([a for a in search_periods(query, [(today - timedelta(days=BACK_DAYS), today)]) if a.url not in read], text)
    log.info("Only %d articles about the story, looking back %d days: %d more to choose from", len(found), BACK_DAYS, len(more))
    found = different_outlets(found + find_articles(more, text, context), MAX_DOWNLOADS)
    return list({a.url: a for a in pool + more}.values()), found


def different_outlets(articles: list[Article], k: int) -> list[Article]:
    """The first k articles from different outlets; a second one per outlet only fills up what is left."""
    first = pick_articles(articles, k=k, per_outlet=1)
    second = [a for a in pick_articles(articles, k=2 * k) if a not in first]
    return first + second[:k - len(first)]


def pick_articles(articles: list[Article], k: int = 6, per_outlet: int = 2) -> list[Article]:
    """The first k articles with at most per_outlet from each outlet, so one outlet cannot dominate."""
    seen, out = defaultdict(int), []
    for a in articles:
        if seen[a.outlet] < per_outlet:
            seen[a.outlet] += 1
            out.append(a)
        if len(out) == k:
            break
    return out


def read_article(a: Article) -> tuple[Article, str | None]:
    """The article with its real headline and date, and its full text. No text = the site doesn't let us read it (headline only)."""
    html = news_scraper.read_page(a)
    text = trafilatura.extract(html) if html else None
    if not text:
        return a, None
    meta = trafilatura.extract_metadata(html, default_url=a.url)
    return a.model_copy(update={"title": meta.title or a.title, "published_at": meta.date or a.published_at}), text


# end of a sentence, also after a closing quote mark, but not after an initial ("U.S.") a title ("Dr."), "v." or a month before its day ("Jan. 15")
SENTENCE_END = re.compile(r"""(?:(?<=[.!?])|(?<=[.!?]["'\u201d\u2019]))(?<![A-Z]\.)(?<!\b(?:Dr|Mr|Ms|St|No|Rs|Lt)\.)(?<!\b(?:Mrs|Gov|Sen|Rep|Gen|Col)\.)(?<!\bet\sal\.)(?<!\bv\.)(?<!\bvs\.)(?!(?:(?<=\b(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\.)|(?<=\bSept\.))\s+\d)\s+""")


def chunks(text: str, size: int = 4) -> list[str]:
    """Groups of 4 sentences."""
    sents = SENTENCE_END.split(text)
    return [" ".join(sents[i:i + size]) for i in range(0, len(sents), size)]


# ---------- truth score ----------

SHINGLE, COPY_OVERLAP = 5, 0.5  # half of the 5-word runs in common = the same agency story reprinted


def load_docs(articles: list[Article]) -> list[dict]:
    """Downloads the articles at the same time."""
    docs = []
    progress.count("Reading the articles", 0, len(articles))
    with ThreadPoolExecutor(8) as ex:
        for article, text in ex.map(read_article, articles):
            docs.append(make_doc(article, text))
            progress.count("Reading the articles", len(docs), len(articles))
    return docs


def is_copy(a: str, b: str) -> bool:
    runs = []
    for t in (a, b):
        w = re.findall(r"\w+", t.lower())
        runs.append({tuple(w[i:i + SHINGLE]) for i in range(len(w) - SHINGLE + 1)})
    smaller = min(len(r) for r in runs)
    return smaller >= 50 and len(runs[0] & runs[1]) / smaller >= COPY_OVERLAP


def drop_copies(docs: list[dict], article_text: str = "") -> list[dict]:
    """Reprints of each other, or of the checked article, count once. The more reliable outlet's version is kept."""
    texts, kept = [article_text], set()
    for d in sorted(docs, key=lambda d: -weight(d["article"])):
        if d["full_text"]:
            if any(is_copy(d["full_text"], t) for t in texts):
                continue
            texts.append(d["full_text"])
        kept.add(d["article"].url)
    return [d for d in docs if d["article"].url in kept]


def make_doc(article: Article, full_text: str | None) -> dict:
    """An article cut into chunks, with one MiniLM vector per chunk so several claims can reuse them."""
    cs = chunks(full_text or f"{article.title}. {article.description or ''}")
    return {"article": article, "full_text": full_text, "chunks": cs,
            "vecs": ml.get().emb.encode(cs, convert_to_tensor=True)}


def closest_chunks(text_vec: torch.Tensor, doc: dict, k: int = 3) -> list[str]:
    """The doc's k chunks closest in meaning, best first."""
    sims = util.cos_sim(text_vec, doc["vecs"])[0]
    return [doc["chunks"][i] for i in sims.topk(min(k, len(doc["chunks"]))).indices.tolist()]


DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def long_date(d: date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def full_dates(text: str, published: date) -> str:
    """'on Tuesday' becomes 'on Tuesday (March 26, 2024)': the last such day up to the publishing date."""
    def weekday(m: re.Match) -> str:
        back = (published.weekday() - DAYS.index(m[0])) % 7
        return f"{m[0]} ({long_date(published - timedelta(days=back))})"

    text = re.sub(rf"\b(?:{'|'.join(DAYS)})\b(?!,? (?:\(|[A-Z][a-z]+\.? \d))", weekday, text)
    text = re.sub(r"\b[Yy]esterday\b", lambda m: f"{m[0]} ({long_date(published - timedelta(days=1))})", text)
    return re.sub(r"\b(?:[Tt]oday|[Tt]onight|[Tt]his (?:morning|afternoon))\b", lambda m: f"{m[0]} ({long_date(published)})", text)


TAG_CHARS = 15000  # what Groq reads of all articles together: its free plan takes 8,000 tokens a minute
MAX_SENTENCE = 500


def sentences_of(text: str) -> list[str]:
    return [s.strip()[:MAX_SENTENCE] for line in text.splitlines() for s in SENTENCE_END.split(line) if s.strip()]


def parts_to_read(doc: dict, text_vecs: torch.Tensor, chars: int) -> list[str]:
    """The article's opening, then each text's closest chunks in turn, until the room is used up. In the article's own order."""
    ranked = [util.cos_sim(v, doc["vecs"])[0].argsort(descending=True).tolist()[:3] for v in text_vecs]
    picked, used = [], 0
    for i in dict.fromkeys([0, *(i for nth in zip(*ranked) for i in nth)]):
        if picked and used + len(doc["chunks"][i]) > chars:
            continue
        picked.append(i)
        used += len(doc["chunks"][i])
    return [doc["chunks"][i] for i in sorted(picked)]


def number_sentences(docs: list[dict], texts: list[str], chars: list[int]) -> tuple[str, dict[int, tuple[int, str]]]:
    """(what Groq reads, sentence number -> (index of its article, the sentence as the article has it)).
    texts: what the parts of each article are picked for. chars: how much Groq may read of each article."""
    vecs = ml.get().emb.encode(texts, convert_to_tensor=True)
    shown, lines = [], {}
    for i, (doc, room) in enumerate(zip(docs, chars, strict=True)):
        a = doc["article"]
        day = date.fromisoformat(a.published_at[:10]) if a.published_at else None
        shown.append(f"\nARTICLE {i + 1}, published {long_date(day) if day else 'on an unknown date'}. Its headline comes first.")
        body = [s for part in parts_to_read(doc, vecs, room) for s in sentences_of(part)]
        for s in dict.fromkeys([a.title, *(s for s in body if s.rstrip(".") != a.title.rstrip("."))]):
            lines[len(lines) + 1] = (i, s)
            shown.append(f"[{len(lines)}] {full_dates(s, day) if day else s}")
    return "\n".join(shown), lines


VERDICT_OF = {"supports": "support", "disputes": "refute"}


def ask_tags(facts: list[str], docs: list[dict], chars: list[int]) -> tuple[dict, set[int]]:
    """({(fact, article): {verdict: its sentences}}, the articles that Groq left out for some fact)."""
    shown, lines = number_sentences(docs, facts, chars)
    listed = "\n".join(f"{n}. {f}" for n, f in enumerate(facts, start=1))
    total = len(docs) * len(facts)
    reply = groq_client.ask_json(prompts.TAG, f"FACTS\n{listed}\n{shown}\n\nGive all {total} tags: {len(docs)} article(s) x {len(facts)} fact(s).",
                                 prompts.TagReply, temperature=0)
    found, missing = defaultdict(dict), {(f, i) for f in range(len(facts)) for i in range(len(docs))}
    for article, fact, answer in [(a.article, fact, answer) for a in reply.articles for fact, answer in a.facts.items()]:
        pair, tag = (int(fact) - 1 if fact.isdigit() else -1, article - 1), answer.lower().split(" ")[0]
        numbers = sorted({int(n) for n in re.findall(r"\d+", answer)})[:2]
        missing.discard(pair)
        if tag == "none":
            continue
        if tag not in VERDICT_OF or not 0 <= pair[0] < len(facts) or not numbers or any(lines.get(n, (None,))[0] != pair[1] for n in numbers):
            log.warning("Tag rejected, it has no real sentence from that article: article %s, fact %s, %s", article, fact, answer)
            continue
        found[pair].setdefault(VERDICT_OF[tag], " ".join(lines[n][1] for n in numbers))
    return found, {i for _, i in missing}


def tag_facts(facts: list[str], docs: list[dict], chars: list[int] | None = None) -> list[list[dict]]:
    """For each fact, one row per article: does it support or dispute the fact? Neutral = it doesn't say.
    Groq reads all of it in one request and answers for every article and fact, with sentence numbers. A tag only counts when the
    number is a real sentence of that article. Both tags for the same fact = no vote. Articles Groq left out are asked again once."""
    if not docs:
        return [[] for _ in facts]
    progress.step(f"Comparing the facts with {len(docs)} article{'s' if len(docs) > 1 else ''}")
    chars = chars or [TAG_CHARS // len(docs)] * len(docs)
    found, left_out = ask_tags(facts, docs, chars)
    if left_out:
        again = sorted(left_out)
        log.warning("Tags: Groq left out %d of %d articles, asking again", len(again), len(docs))
        more, still = ask_tags(facts, [docs[i] for i in again], [chars[i] for i in again])
        for (f, n), tags in more.items():
            found.setdefault((f, again[n]), tags)
        if still:
            log.warning("Tags: still no complete answer for %s", [docs[again[n]]["article"].outlet for n in still])

    vecs, rows = ml.get().emb.encode(facts, convert_to_tensor=True), []
    for f, fact in enumerate(facts):
        rows.append([])
        for i, doc in enumerate(docs):
            tags = found.get((f, i), {})
            verdict, passage = next(iter(tags.items())) if len(tags) == 1 else ("neutral", None)
            near = closest_chunks(vecs[f], doc, k=1)[0]
            rows[f].append({"article": doc["article"], "full_text": doc["full_text"], "near": near, "verdict": verdict, "passage": passage or near})
            log.info("Tag: %s | %s | %s | %s", fact[:70], doc["article"].outlet, "both, no vote" if len(tags) == 2 else verdict, (passage or "")[:160])
    return rows


VOTE = 0.9  # how much one tag counts: the sentence is real, but it can still be misread
START = 0.5  # the votes that both sides start with: they keep the score away from 0% and 100%
START_ALONE = 1.0  # the same when only one outlet takes a side: it stays between 30% and 70%, so there is no clear verdict


def vote(evidence: list[dict]) -> dict:
    """One vote per outlet, from its latest article that takes a side, because early reports get corrected. Neutral = the article
    doesn't say, so it is no vote. S = support, R = refute: the sum of VOTE x the outlet's weight.
    Bayesian (Beta) score: start at 50% and let each vote move it, so a few votes never give 100%.
    truth = (S + start) / (S + R + 2 x start). confidence = how clearly the Beta curve lies on one side of 50%: 0 = undecided, 1 = certain."""
    ballots = {}
    for e in sorted(evidence, key=lambda e: e["article"].published_at or ""):  # the latest article comes last and wins
        if e["verdict"] != "neutral":
            ballots[outlet_key(e["article"].outlet)] = (e["verdict"], weight(e["article"]) * VOTE)
    if not ballots:
        return {"truth": None, "confidence": 0.0}
    support = sum(w for v, w in ballots.values() if v == "support")
    refute = sum(w for v, w in ballots.values() if v == "refute")
    start = START if len(ballots) > 1 else START_ALONE
    likely_true = float(beta.sf(0.5, support + start, refute + start))  # chance that the true share of support is above 50%
    return {"truth": (support + start) / (support + refute + 2 * start), "confidence": abs(2 * likely_true - 1)}


def judge_facts(facts: list[str], docs: list[dict]) -> dict:
    """Judges each fact on its own and averages them, unless one is false. The main (first) fact counts twice.
    An unproven fact lowers the confidence, not the truth. No truth score when less than half of the claim is proven."""
    per_fact = tag_facts(facts, docs)
    claims = [{"text": fact, "main": i == 0, **vote(rows), "votes": vote_rows(rows)} for i, (fact, rows) in enumerate(zip(facts, per_fact))]
    return average_facts(claims) | {"claims": claims, "evidence": strongest(per_fact)}


def vote_rows(evidence: list[dict]) -> list[dict]:
    return [{"outlet": e["article"].outlet, "url": e["article"].url, "published": _published(e["article"]), "verdict": e["verdict"],
             "passage": e["passage"]} for e in evidence]


MIN_DISPUTING = 2  # outlets that must dispute a fact before it decides the overall score
FALSE_BELOW = 0.3  # the side panel shows "Likely false" up to here


def is_false(claim: dict) -> bool:
    disputing = {outlet_key(v["outlet"]) for v in claim["votes"] if v["verdict"] == "refute"}
    return claim["truth"] is not None and claim["truth"] <= FALSE_BELOW and len(disputing) >= MIN_DISPUTING


def average_facts(claims: list[dict]) -> dict:
    """The overall truth and confidence from the facts' own scores. A false fact decides: "the bridge collapsed because of
    an earthquake" is false even though the bridge did collapse."""
    if false := [c for c in claims if is_false(c)]:
        worst = min(false, key=lambda c: (c["truth"], -c["confidence"]))
        return {"truth": worst["truth"], "confidence": worst["confidence"]}
    weights = [2 if c["main"] else 1 for c in claims]
    proven = [(c["truth"], w) for c, w in zip(claims, weights) if c["truth"] is not None]
    proven_weight = sum(w for _, w in proven)
    truth = sum(t * w for t, w in proven) / proven_weight if proven_weight * 2 >= sum(weights) else None
    confidence = sum(c["confidence"] * w for c, w in zip(claims, weights)) / sum(weights)
    return {"truth": truth, "confidence": confidence}


def strongest(per_fact: list[list[dict]]) -> list[dict]:
    """One line per article for the source list: a refuted fact matters most, then a supported one."""
    rank = {"refute": 2, "support": 1, "neutral": 0}
    return [max(rows, key=lambda e: rank[e["verdict"]]) for rows in zip(*per_fact)]


# ---------- political meter: how far the text goes beyond what the articles say ----------

TEXT_CHARS = 6000  # the most Groq reads of the text itself
READ_CHARS = 12000  # ... and of the text and all articles together, so a longer text leaves less room for the articles
GAPS = {"louder", "one_sided", "unbacked", "against"}  # how a slant differs from the articles. Only shown: they all count the same
CALM = 0.4  # a sentence without a slant pulls the score this much to the center
COMMON = 2  # outlets that use the same words themselves: then it is how the story is reported, not a slant

ZONES = [(0.2, "Center"), (0.5, "Lean {}"), (0.75, "{}"), (1.01, "Far {}")]  # by distance from the center, the same on both sides


def zone(x: float) -> str:
    name = next(name for limit, name in ZONES if abs(x) < limit).format("left" if x < 0 else "right")
    return name[0].upper() + name[1:]


LONG_TEXT = 1500  # characters: with a whole article, medium thinking used up Groq's limit before the answer, 3 times out of 3


def points_and_meter(text: str, docs: list[dict]) -> tuple[dict, dict | None]:
    """(the points the articles agree on, as a summary; the political meter of the text). One Groq request for both.
    Publishers and their reputation play no part: only what the articles say does."""
    if not docs:
        return {"facts": [], "dropped": []}, None
    progress.step("Working out the political score")
    text = text[:TEXT_CHARS]
    shown, lines = number_sentences(docs, [text], [min(9000, READ_CHARS - len(text)) // len(docs)] * len(docs))
    reply = groq_client.ask_json(prompts.POINTS, f"TEXT\n{text}\n{shown}", prompts.PointsReply, temperature=0,
                                 effort="low" if len(text) > LONG_TEXT else "medium")
    return agreed_points(reply.points, lines, docs), meter(text, real_slants(reply.slants, text, lines, docs), len(docs))


def agreed_points(points: list[prompts.Point], lines: dict[int, tuple[int, str]], docs: list[dict]) -> dict:
    """The points that more outlets state than contradict. Each is shown as an article's own sentence, never in Groq's words."""
    def outlets(numbers: list[int]) -> list[str]:
        return list(dict.fromkeys(docs[lines[n][0]]["article"].outlet for n in numbers if n in lines))

    facts, dropped = {}, []
    for p in points:
        said = [n for n in p.yes if n in lines]
        backing, against = outlets(p.yes), outlets(p.no)
        if not said:
            dropped.append({"text": p.text, "reason": "unknown source"})
        elif len(against) >= len(backing):
            dropped.append({"text": p.text, "reason": f"the articles disagree: {', '.join(backing)} against {', '.join(against)}"})
        else:
            i, sentence = lines[said[0]]
            facts.setdefault(sentence, {"text": sentence, "outlet": docs[i]["article"].outlet, "date": (docs[i]["article"].published_at or "")[:10]})
    return {"facts": list(facts.values()), "dropped": dropped}


def in_quotes(words: str, text: str) -> bool:
    """True when the text has these words only inside quotation marks. A long phrase is looked up by its first words."""
    return own_words(" ".join(words.split()[:12]), text) == "only used inside someone's quoted words"


def own_words(quote: str, text: str) -> str | None:
    """None if the outlet itself uses these exact words, else why the quote is rejected."""
    q = norm_text(quote).strip(" .,;:\"'")
    if not q or len(q.split()) > 15:
        return "quote is empty or too long"
    found = False
    for para in text.splitlines():
        p = norm_text(para)
        for m in re.finditer(rf"(?<!\w){re.escape(q)}(?!\w)", p):
            found = True
            in_speech = p[:m.start()].count('"') % 2 == 1 or (p[:m.start()].endswith("'") and p[m.end():].startswith("'"))
            if not in_speech:
                return None
    return "only used inside someone's quoted words" if found else "quote not found"


def real_slants(slants: list[prompts.Slant], text: str, lines: dict[int, tuple[int, str]], docs: list[dict]) -> list[dict]:
    """The slants that code can confirm: the words are in the text, the articles don't use them too, and the sentence is in an article.
    Missing facts (unbacked) and strong words (louder) can stand without a sentence."""
    whole, kept = norm_text(text), []
    for s in slants:
        words = norm_text(s.words).strip(" .,;:\"'")
        users = {d["article"].outlet for d in docs if own_words(words, "\n".join([d["article"].title, d["full_text"] or " ".join(d["chunks"])])) is None}
        if not words or words not in whole or s.side not in ("left", "right") or s.gap not in GAPS:
            problem = "not in the text, or an unknown side or gap"
        elif s.gap != "unbacked" and s.sentence not in lines and (s.gap, s.sentence) != ("louder", 0):
            problem = "no real article sentence behind it"
        elif s.speaker.strip().lower() != "writer" or in_quotes(words, text):
            problem = "the text only passes on somebody's view"
        elif len(users) >= COMMON:
            problem = f"used by {', '.join(sorted(users))} too"
        elif any(words in norm_text(k["words"]) or norm_text(k["words"]) in words for k in kept):
            problem = "counted already"
        else:
            i, sentence = lines.get(s.sentence, (None, None)) if s.gap != "unbacked" else (None, None)  # an insult often has no counterpart
            kept.append({"words": s.words, "side": s.side, "gap": s.gap, "sentence": sentence,
                         "outlet": None if i is None else docs[i]["article"].outlet})
            continue
        log.info("Slant dropped, %s: %s", problem, s)
    return kept


def meter(text: str, slants: list[dict], articles: int) -> dict:
    """score = (right - left) / (right + left + 2 + 0.4 x calm sentences), from -1 to +1, where left and right are numbers of slants.
    The 2 keeps a single slant away from the ends, like the two votes that the truth score starts with."""
    left, right = (sum(s["side"] == side for s in slants) for side in ("left", "right"))
    calm = sum(not any(norm_text(s["words"]) in norm_text(sentence) for s in slants) for sentence in sentences_of(text))
    score = round((right - left) / (right + left + 2 + CALM * calm), 2)
    log.info("Meter: %s, left %s, right %s, %d calm sentences, slants: %s", score, left, right, calm, slants)
    note = f"Compared with {articles} article{'s' if articles > 1 else ''} about the same story."
    if not slants:
        note += " Nothing in the text goes further than they do."
    if articles < 3:
        note += " That is too few to be sure."
    if len(text) == TEXT_CHARS:
        note += " Only the first part of the text was read."
    return {"score": score, "label": zone(score), "note": note, "slants": slants}


# ---------- Groq: fact/opinion split with search terms, verified summary ----------

def search_terms(text: str) -> prompts.SearchTerms:
    return groq_client.ask_json(prompts.TERMS, f"TODAY: {date.today()}\n\nCLAIM: {text}", prompts.SearchTerms, temperature=0)


MAX_FACTS = 3


YEAR = re.compile(r"\b(?:19|20)\d\d\b")
ASKS = {"subject": "exactly who or what this is about", "place": "where it happened", "time": "when it happened"}


def names_something(text: str) -> bool:
    """True when a word inside a sentence has a capital letter, as names have. Such a text can be looked up."""
    words = [w.strip(".,;:!?\"'()\u2018\u2019\u201c\u201d") for s in sentences_of(text) for w in s.split()[1:]]
    return any(len(w) > 1 and w[0].isupper() and w not in DAYS and w not in calendar.month_name for w in words)


def split_claim(text: str, context: str | None) -> tuple[list[str], str, prompts.SearchTerms]:
    """(short facts, main one first; opinion; search terms). Typed text that is too vague is refused, with what to add.
    context: everything the text was picked from. It often has the name or city that a headline leaves out."""
    progress.step("Picking the facts to check")
    reply = groq_client.ask_json(prompts.SPLIT, f"TODAY: {date.today()}\n\nTEXT: {text}\n\nCONTEXT: {(context or '(none)')[:3000]}", prompts.SplitReply,
                                 temperature=0)
    facts = [f.strip() for f in reply.facts if f.strip()][:MAX_FACTS]
    if context is None:  # snips and videos have their own check for this
        if not facts:
            raise InvalidInputError("There is no fact to check here, only an opinion or a question. Add something a news report could confirm, such as who did what.")
        if "subject" in reply.missing and not names_something(text):
            *asks, last = [ask for key, ask in ASKS.items() if key in reply.missing]
            raise InvalidInputError(f"This is too vague to check. Add {', '.join(asks)}{' and ' if asks else ''}{last}.")
    known = set(YEAR.findall(f"{text} {context or ''}"))
    kept = [f for f in facts if set(YEAR.findall(f)) <= known]  # a year that the user didn't write must not be judged
    return kept or [text], reply.opinion, reply


def norm_text(t: str) -> str:
    t = t.lower().replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = re.sub("[\u2010\u2011]", "-", t)
    return re.sub(r"\s+", " ", t).strip()


def _nums(t: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)*", t))


def summarize(evidence: list[dict]) -> dict:
    """3-5 facts from the newest sources; each kept only if its quote and every number are found in its source."""
    if not evidence:
        return {"facts": [], "dropped": []}
    progress.step("Summing up what the sources report")
    ev = sorted(evidence, key=lambda e: e["article"].published_at or "", reverse=True)[:6]
    src = {f"S{i + 1}": e for i, e in enumerate(ev)}
    text = {k: (e["full_text"] or e["near"])[:700] for k, e in src.items()}
    excerpts = "\n".join(f"[{k}] {text[k]}" for k in src)
    reply = groq_client.ask_json(prompts.SUMMARY, f"Source excerpts:\n{excerpts}", prompts.SummaryReply)
    return verify_facts(reply.facts, src, text)


def verify_facts(replies: list, src: dict[str, dict], text: dict[str, str]) -> dict:
    """Keeps a fact only if its quote and every number are in the source it names. src and text are keyed S1, S2, ..."""
    facts, dropped = [], []
    for f in replies:
        if f.source not in src:
            dropped.append({"text": f.text, "reason": "unknown source"})
            continue
        q_words = re.findall(r"[a-z0-9']+", norm_text(f.quote))
        s_words = set(re.findall(r"[a-z0-9']+", norm_text(text[f.source])))
        quote_ok = len(q_words) >= 5 and sum(w in s_words for w in q_words) / len(q_words) >= 0.9
        nums_ok = _nums(f.text) <= _nums(text[f.source])
        if quote_ok and nums_ok:
            a = src[f.source]["article"]
            facts.append({"text": f.text, "outlet": a.outlet, "date": (a.published_at or "")[:10]})
        else:
            dropped.append({"text": f.text, "reason": "quote not found" if not quote_ok else "number not in source"})
    return {"facts": facts, "dropped": dropped}


# ---------- old news: the first reports, then the latest ones ----------

EARLY_DOWNLOADS, LATE_DOWNLOADS = 6, 4  # of the MAX_DOWNLOADS
PER_END = 3  # articles from the start of the story, and from its end
ASK_YEAR = "I couldn't find out when this happened. Add the year to your text and check it again."


def event_days(when: str) -> tuple[date, date] | None:
    """The first and last day of the first reports: 5 days for a known day, else the whole month or year.
    None = not known, or still to come."""
    try:
        if YEAR.fullmatch(when):
            days = date(int(when), 1, 1), date(int(when), 12, 31)
        else:
            by_month = re.fullmatch(r"\d{4}-\d\d", when)
            first = date.fromisoformat(f"{when}-01" if by_month else when)
            days = first, first + timedelta(days=30 if by_month else 5)
    except ValueError:
        return None
    return days if days[0] <= datetime.now(UTC).date() else None


def is_old(when: str) -> bool:
    days = event_days(when)
    return days is not None and days[1] < datetime.now(UTC).date() - timedelta(days=BACK_DAYS)


def year_in(text: str) -> str:
    """The year in the text, if there is exactly one."""
    years = set(YEAR.findall(text))
    return years.pop() if len(years) == 1 and event_days(min(years)) else ""


def event_date(docs: list[dict], story: str) -> str:
    """When the story happened, read from later articles about it. "" = they don't say. The year must be in the sentence Groq points to."""
    if not docs:
        return ""
    progress.step("Finding out when this happened")
    shown, lines = number_sentences(docs, [story], [TAG_CHARS // len(docs)] * len(docs))
    reply = groq_client.ask_json(prompts.EVENT_DATE, f"STORY: {story}\n{shown}", prompts.EventDateReply, temperature=0)
    if reply.sentence not in lines:
        return ""
    i, sentence = lines[reply.sentence]
    published = docs[i]["article"].published_at
    dated = full_dates(sentence, date.fromisoformat(published[:10])) if published else sentence
    log.info("Date of the story: %s, from: %s", reply.date, sentence)
    return reply.date if event_days(reply.date) and reply.date[:4] in dated else ""


def by_date(articles: list[Article]) -> list[Article]:
    """Oldest first, articles without a date last."""
    return sorted(articles, key=lambda a: a.published_at or "9999")


def find_old_story(query: str, when: str, story: str, context: str | None) -> tuple[list[Article], list[dict]]:
    """(everything found, the downloaded articles): the start of the story and the latest news about it.
    When the month isn't known, the latest articles are read first, because they often say when it began."""
    today = datetime.now(UTC).date()
    recent = closest_first(search_periods(query, [(today - timedelta(days=BACK_DAYS), today)]), story)
    late, late_docs = pick_articles(recent, k=MAX_CANDIDATES), None
    if len(when) <= 4:  # nothing, or only a year
        late = same_story(late, story, context, old=True)
        late_docs = load_docs(different_outlets(late, LATE_DOWNLOADS))
        when = event_date(late_docs, story) or when
        if not when:
            raise InvalidInputError(ASK_YEAR)

    first, last = event_days(when)
    near = (first - timedelta(days=1), min(last, today))
    wide = (first - timedelta(days=BACK_DAYS), min(last + timedelta(days=BACK_DAYS), today))
    log.info("Old news: %s, first reports from %s to %s", query, *near)
    found = closest_first([a for a in search_periods(query, [near, wide]) if is_within(a, wide)], story)
    early = pick_articles([a for a in found if a not in late], k=MAX_CANDIDATES)
    if late_docs is None:  # one request for both ends
        matched = same_story(early + late[:MAX_CANDIDATES // 2], story, context, old=True)
        early, late = [a for a in matched if a in early], [a for a in matched if a in late]
        late_docs = load_docs(different_outlets(by_date(late)[::-1], LATE_DOWNLOADS))
    else:
        early = same_story(early, story, context, old=True)
    log.info("Old news: %d early and %d late articles about the story", len(early), len(late))
    everything = {a.url: a for a in found + recent}
    return closest_first(list(everything.values()), story), load_docs(different_outlets(by_date(early), EARLY_DOWNLOADS)) + late_docs


def both_ends(docs: list[dict]) -> list[dict]:
    """The 3 earliest and the 3 latest articles from different outlets, oldest first. Whatever one end lacks, the others fill up.
    Articles we could only read the headline of come last."""
    ordered = sorted(docs, key=lambda d: d["article"].published_at or "9999")
    readable = [d for d in ordered if d["full_text"]]
    chosen, outlets = [], set()
    for end in (readable, readable[::-1]):
        taken = 0
        for d in end:
            if taken < PER_END and d["article"].outlet not in outlets:
                chosen.append(d)
                outlets.add(d["article"].outlet)
                taken += 1
    urls = {d["article"].url for d in chosen}
    for d in readable + ordered:
        if len(urls) < MAX_SOURCES:
            urls.add(d["article"].url)
    return [d for d in ordered if d["article"].url in urls]


def timeline(docs: list[dict], story: str) -> dict:
    """How the story developed, oldest first. Each line is a sentence from an article: Groq only picks its number."""
    dated = [d for d in docs if d["article"].published_at]
    if not dated:
        return {"facts": [], "dropped": [], "timeline": True}
    progress.step("Putting the story in order")
    shown, lines = number_sentences(dated, [story], [700] * len(dated))
    reply = groq_client.ask_json(prompts.TIMELINE, f"STORY: {story}\n{shown}", prompts.TimelineReply, temperature=0)
    picked = {}
    for n in reply.sentences:
        if n not in lines:
            log.warning("Timeline: sentence %d doesn't exist", n)
            continue
        i, sentence = lines[n]
        picked.setdefault(i, sentence)
    facts = [{"text": picked[i], "outlet": dated[i]["article"].outlet, "date": dated[i]["article"].published_at[:10]} for i in sorted(picked)]
    return {"facts": facts, "dropped": [], "timeline": True}


# ---------- the whole pipeline ----------

def run_pipeline(claim: str, context: str | None = None, meter_text: str | None = None, old: bool = False) -> dict:
    """context: the full text the claim was picked from. meter_text: the same, when the political meter should judge all of it.
    old: the user says it is old news. A story that clearly happened more than a month ago counts as old news too."""
    t0 = time.time()
    progress.part(10)
    facts, opinion, terms = split_claim(claim, context)
    progress.part(15)
    factchecks = news_clients.google_factchecks(facts[0])
    story, when = " ".join(facts), terms.when.strip()
    old = old or is_old(when)
    progress.part(60 if old else 40)
    if old:
        query = query_text(terms)
        pool, docs = find_old_story(query, when if event_days(when) else year_in(claim), story, context)
        docs = both_ends(drop_copies(docs))
    else:
        query, pool = search_story(terms)
        progress.part(60)
        pool = closest_first(pool, story)
        pool, articles = find_recent_story(pool, query, when, story, context)
        docs = drop_copies(load_docs(articles))
        docs = sorted(docs, key=lambda d: d["full_text"] is None)[:MAX_SOURCES]  # full articles before headline-only ones
    progress.part(80)
    res = judge_facts(facts, docs)
    progress.part(100)
    points, lean = points_and_meter(meter_text or claim, docs) if terms.political else (None, None)
    if old:
        summary = timeline(docs, story)
    else:
        summary = points or summarize(res["evidence"])
    return {
        "claim": claim, "fact": " ".join(facts), "opinion": opinion or None, "query": query,
        "truth": res["truth"], "confidence": res["confidence"], "claims": res["claims"],
        "political": terms.political, "meter": lean, "summary": summary,
        "factchecks": [f.model_dump() for f in factchecks],
        "evidence": res["evidence"],
        "took_seconds": round(time.time() - t0, 1),
    }


# ---------- the result ----------

def _published(a: Article) -> date | None:
    return date.fromisoformat(a.published_at[:10]) if a.published_at else None


def source_rows(evidence: list[dict]) -> list[dict]:
    return [{"outlet": e["article"].outlet, "title": e["article"].title, "url": e["article"].url,
             "published": _published(e["article"]), "verdict": e["verdict"], "passage": e["passage"],
             "headline_only": e["full_text"] is None}
            for e in evidence]


def make_result(r: dict, input_type: str, raw_text: str | None) -> dict:
    """What the user gets back. Nothing is saved on the server: the extension keeps it in the browser."""
    return {
        "id": uuid.uuid4(), "created_at": datetime.now(UTC), "input_type": input_type, "raw_text": raw_text,
        **{k: r[k] for k in ("claim", "fact", "opinion", "query", "truth", "confidence", "political", "meter",
                             "summary", "factchecks", "took_seconds")},
        **{k: r.get(k) for k in ("article", "claims", "framing")},  # article and framing: links only
        "sources": source_rows(r["evidence"]),
    }


async def create_check(claim: str, input_type: str = "text", raw_text: str | None = None, meter_text: str | None = None,
                       old: bool = False) -> dict:
    r = await asyncio.to_thread(run_pipeline, claim, raw_text, meter_text, old)  # models and HTTP calls are blocking: keep them off the event loop
    return make_result(r, input_type, raw_text)
