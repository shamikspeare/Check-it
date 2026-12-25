"""Checks a news article from its link: accuracy (are its claims true?) and framing (does its wording or what it leaves
out mislead?). One set of sources, without the article's own outlet, is used for everything.

Guardrail: Groq only picks sentence numbers and copies quotes. Code checks every number and quote, and calculates both scores.
"""
import asyncio
import ipaddress
import re
import socket
import time
from collections import Counter
from datetime import date, timedelta
from urllib.parse import urljoin, urlparse

import httpx
import trafilatura

from app.core import groq_client, ml, news_clients, progress
from app.core.errors import InvalidInputError, UpstreamError
from app.core.news_clients import Article
from app.features.checks import service as checks_service
from app.features.links import prompts

# ---------- step 1: download the article ----------

MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 5
MIN_ARTICLE_CHARS = 500  # less text than this is a paywall, a video page or a home page
USE_SCREENSHOT = "Upload a screenshot of it instead."

_http = httpx.Client(timeout=15, follow_redirects=False, headers={
    "User-Agent": "Mozilla/5.0 (compatible; ArticleReader/1.0)", "Accept": "text/html", "Accept-Language": "en"})


def require_public(url: str) -> None:
    """Only public web addresses, so a link can't make the server read its own network (localhost, routers, cloud metadata)."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise InvalidInputError("Only http and https links can be checked.")
    try:
        found = socket.getaddrinfo(parts.hostname, None)
    except (socket.gaierror, UnicodeError) as e:
        raise InvalidInputError(f"No website found at {parts.hostname}. Check the link.") from e
    if not all(ipaddress.ip_address(info[4][0]).is_global for info in found):
        raise InvalidInputError("This link doesn't point to a public website.")


def fetch_page(url: str) -> tuple[bytes, str]:
    """(html, final address). Follows redirects by hand so every address is checked."""
    progress.step("Reading the article")
    for _ in range(MAX_REDIRECTS + 1):
        require_public(url)
        try:
            with _http.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code != 200:
                    raise InvalidInputError(f"The site refused to open the article (HTTP {r.status_code}). {USE_SCREENSHOT}")
                if "html" not in r.headers.get("content-type", ""):
                    raise InvalidInputError("The link is not a web page.")
                body = b""
                for part in r.iter_bytes():
                    body += part
                    if len(body) > MAX_PAGE_BYTES:
                        raise InvalidInputError("The page is larger than 5 MB.")
                return body, url
        except httpx.HTTPError as e:
            raise InvalidInputError(f"The article could not be downloaded ({type(e).__name__}). {USE_SCREENSHOT}") from e
    raise InvalidInputError("The link redirects too many times.")


def read_article(html: bytes, url: str) -> dict:
    """Title, outlet, date and text."""
    text = trafilatura.extract(html) or ""
    meta = trafilatura.extract_metadata(html, default_url=url)
    if len(text) < MIN_ARTICLE_CHARS or not meta or not meta.title:
        raise InvalidInputError(f"No readable article found: it may be behind a paywall. {USE_SCREENSHOT}")
    outlet = meta.sitename or urlparse(url).hostname.removeprefix("www.")
    return {"url": url, "title": meta.title, "outlet": outlet, "text": text, "published": meta.date}


# ---------- step 2: pick the claims ----------

MAX_PICK_CHARS = 6000  # what Groq sees of the article: the claims that matter are near the top
MAX_CLAIMS = 5


def split_sentences(text: str) -> list[str]:
    return [s for s in checks_service.sentences_of(text) if len(s) >= 20]


def pick_claims(article: dict) -> tuple[list[str], bool]:
    """(the main claim first, then up to 4 more, copied word for word from the article; whether the article is political)."""
    progress.step("Picking the facts to check")
    lines, size = [article["title"]], 0
    for s in split_sentences(article["text"]):
        size += len(s)
        if size > MAX_PICK_CHARS:
            break
        lines.append(s)
    numbered = "\n".join(f"[{i}] {s}" for i, s in enumerate(lines))
    reply = groq_client.ask_json(prompts.PICK_CLAIMS, numbered, prompts.PickReply, temperature=0)
    if reply.language != "en":
        raise InvalidInputError("Only English articles are supported for now.")
    if not reply.has_claim:
        raise InvalidInputError("No checkable claim found in this article.")
    picked = list(dict.fromkeys([reply.main, *reply.others]))[:MAX_CLAIMS]
    bad = [n for n in picked if not 0 <= n < len(lines)]
    if bad:
        raise UpstreamError(f"Groq picked sentence numbers that don't exist: {bad}")
    return [lines[n] for n in picked], reply.political


# ---------- step 3: one set of sources ----------

MAX_SOURCES = 6


def same_outlet(a: Article, article: dict) -> bool:
    x, y = (urlparse(u).netloc.lower().removeprefix("www.") for u in (a.url, article["url"]))
    return (x == y or x.endswith("." + y) or y.endswith("." + x)
            or checks_service.outlet_key(a.outlet) == checks_service.outlet_key(article["outlet"]))


def find_sources(article: dict, claim: str, pool: list[Article]) -> list[dict]:
    """Up to 6 downloaded articles about the same story, each from another outlet."""
    story = f"{article['title']}. {claim}"
    pool = checks_service.closest_first([a for a in pool if not same_outlet(a, article)], story)
    found = checks_service.pick_articles(pool, k=checks_service.MAX_CANDIDATES, per_outlet=1)
    matched = checks_service.same_story(found, story, context=article["text"])
    docs = checks_service.drop_copies(checks_service.load_docs(matched[:checks_service.MAX_DOWNLOADS]), article["text"])
    return sorted(docs, key=lambda d: d["full_text"] is None)[:MAX_SOURCES]  # full articles before headline-only ones


# ---------- step 4: accuracy ----------

MIN_DECISIVE = 2  # sources that must support or refute a claim before it gets a truth score


def score_claims(claims: list[str], docs: list[dict]) -> tuple[dict, list[dict]]:
    """({truth, confidence, claims}, the main claim's evidence). The main claim counts twice, unverified ones not at all."""
    out, per_claim = [], checks_service.tag_facts(claims, docs)
    for i, (text, rows) in enumerate(zip(claims, per_claim)):
        r, verified = checks_service.vote(rows), is_verified(rows)
        out.append({"text": text, "main": i == 0,
                    "truth": r["truth"] if verified else None, "confidence": r["confidence"] if verified else 0.0,
                    "votes": checks_service.vote_rows(rows)})
    return average_claims(out) | {"claims": out}, per_claim[0]


def is_verified(votes: list[dict]) -> bool:
    return sum(v["verdict"] != "neutral" for v in votes) >= MIN_DECISIVE


def average_claims(out: list[dict]) -> dict:
    """The article's accuracy and confidence from its claims' own scores."""
    scored = [(c["truth"], 2 if c["main"] else 1) for c in out if c["truth"] is not None]
    enough = scored and len(scored) * 2 >= len(out)  # more than half unverified: no accuracy score
    truth = sum(t * w for t, w in scored) / sum(w for _, w in scored) if enough else None
    return {"truth": truth, "confidence": sum(c["confidence"] for c in out) / len(out)}


# ---------- step 5: framing ----------

MIN_AGREE = 3  # sources that must agree before anything is flagged
PEER_DAYS = 2  # framing only compares with sources published up to 2 days after the article: it can't include later news

CRIME = re.compile(r"terror|rapist|\brape|murder|killer|traffick|assault|abuser|molest|criminal|fraud|extremis|lynch|militant", re.I)
ACCUSED = re.compile(r"accused|alleged|suspect|charged|on trial|facing", re.I)
CONVICTED = re.compile(r"convicted|found guilty|pleaded guilty|pled guilty|sentenced", re.I)
CLEARED = re.compile(r"acquitted|not guilty|(?:not|never) (?:been )?convicted|cleared of", re.I)
OFFICIAL = re.compile(r"police|officials?\b|authorit|court|judge|prosecutor|government|ministry|minister|army|agency|designated", re.I)


def full_text(doc: dict) -> str:
    return doc["full_text"] or " ".join(doc["chunks"])


def proven(quote: str) -> bool:
    """True when the quote reports a conviction, or police, a court or a government using the strong word. A charge is not proof."""
    if CLEARED.search(quote):
        return False
    return bool(CONVICTED.search(quote) or (OFFICIAL.search(quote) and CRIME.search(quote) and not ACCUSED.search(quote)))


def judge_wording(item: prompts.WordingItemReply, src: dict[str, dict]) -> dict:
    """Groq compared the words; code decides whether enough sources agree to flag them."""
    b = item.basis
    basis = b.quote if b and b.quote.strip() and b.source in src and checks_service.norm_text(b.quote) in checks_service.norm_text(full_text(src[b.source])) else None
    is_proven = basis is not None and proven(basis)

    rows = {}
    for s in item.sources:
        if s.source not in src or s.source in rows or checks_service.own_words(s.quote, full_text(src[s.source])):
            continue
        compare, counted = s.compare, True
        if compare == "softened" and CRIME.search(s.quote):  # calling someone guilty only counts when it is proven
            counted = is_proven or bool(ACCUSED.search(s.quote) or CONVICTED.search(s.quote))
        if compare == "exaggerated" and is_proven and CRIME.search(item.article_quote):
            compare = "fair"  # a strong word for something proven is accurate
        rows[s.source] = {"outlet": src[s.source]["article"].outlet, "quote": s.quote, "compare": compare, "counted": counted}

    mentions = [r for r in rows.values() if r["compare"] != "cant_tell"]
    raw = Counter(r["compare"] for r in mentions)
    label, agree = "cant_judge", raw["fair"]
    if len(mentions) >= MIN_AGREE:
        if (raw["softened"] + raw["exaggerated"]) * 2 <= len(mentions):
            label = "fair"
        for kind in ("softened", "exaggerated"):
            backing = sum(r["compare"] == kind and r["counted"] for r in mentions)
            if backing >= MIN_AGREE and backing * 2 > len(mentions):
                label, agree = kind, backing
    return {"subject": item.subject, "article_quote": item.article_quote, "label": label, "agree": agree,
            "mentions": len(mentions), "basis": basis, "sources": list(rows.values())}


def shown_text(doc: dict, claim_vec, limit: int = 1200) -> str:
    """What Groq sees of a source: its opening plus the 2 parts closest to the main claim, with the outlet's name hidden."""
    parts = list(dict.fromkeys([doc["chunks"][0], *checks_service.closest_chunks(claim_vec, doc, k=2)]))
    text = "\n".join(p[:limit // len(parts)] for p in parts)
    return re.sub(re.escape(doc["article"].outlet), "[outlet]", text, flags=re.I)


def key_facts(docs: list[dict], claim_vec) -> dict:
    """{"facts", "dropped"}: the story's key facts, each proven by a quote. Also used as the summary on the card."""
    if not docs:
        return {"facts": [], "dropped": []}
    progress.step("Summing up what the sources report")
    src = {f"S{i}": d for i, d in enumerate(docs, start=1)}
    text = {k: shown_text(d, claim_vec) for k, d in src.items()}
    excerpts = "\n\n".join(f"[{k}] {t}" for k, t in text.items())
    reply = groq_client.ask_json(prompts.KEY_FACTS, f"Source excerpts:\n{excerpts}", prompts.KeyFactsReply, temperature=0)
    return checks_service.verify_facts(reply.facts, src, text)


OWN_CHARS, PEER_CHARS = 6000, 9000  # what Groq reads of the article itself, and of all sources together


def check_facts(facts: list[dict], article_doc: dict, peers: list[dict]) -> list[dict]:
    """Which facts that 3+ sources report does the article include? Groq points to the sentences, code counts."""
    if not facts:
        return []
    room = [OWN_CHARS] + [PEER_CHARS // len(peers)] * len(peers)
    out = []
    for f, (own, *votes) in zip(facts, checks_service.tag_facts([f["text"] for f in facts], [article_doc, *peers], room)):
        outlets = list(dict.fromkeys(e["article"].outlet for e in votes if e["verdict"] == "support"))
        if len(outlets) >= MIN_AGREE:
            out.append({"text": f["text"], "outlets": outlets,
                        "status": {"support": "included", "refute": "contradicted", "neutral": "missing"}[own["verdict"]]})
    return out


def peers_of(article: dict, docs: list[dict]) -> list[dict]:
    if not article["published"]:
        return docs
    last = (date.fromisoformat(article["published"]) + timedelta(days=PEER_DAYS)).isoformat()
    return [d for d in docs if (d["article"].published_at or "")[:10] <= last]


def check_framing(article: dict, docs: list[dict], facts: list[dict], claim_vec) -> dict:
    """Wording = fair items / items judged. Completeness = key facts included / key facts 3+ sources report. Score = their average."""
    result = {"score": None, "label": "Can't judge", "wording": None, "completeness": None, "items": [], "key_facts": [], "dropped": []}
    peers = peers_of(article, docs)
    if len(peers) < MIN_AGREE:
        why = "source(s) published around the same time as the article" if len(docs) >= MIN_AGREE else "source(s) found"
        return result | {"note": f"Only {len(peers)} {why}; framing needs {MIN_AGREE}."}

    progress.step("Checking what the article plays up or leaves out")
    src = {f"S{i}": d for i, d in enumerate(peers, start=1)}
    text = f"{article['title']}\n{article['text']}"
    sources = "\n\n".join(f"[{k}] {shown_text(d, claim_vec)}" for k, d in src.items())
    reply = groq_client.ask_json(prompts.WORDING, f"ARTICLE:\n{text[:3000]}\n\nSOURCES:\n{sources}", prompts.WordingReply, temperature=0)
    for item in reply.items:
        problem = checks_service.own_words(item.article_quote, text)
        if problem:
            result["dropped"].append({"text": f"{item.subject}: \"{item.article_quote}\"", "reason": problem})
        else:
            result["items"].append(judge_wording(item, src))

    own = Article(outlet=article["outlet"], title=article["title"], description=None, url=article["url"], published_at=article["published"])
    result["key_facts"] = check_facts(facts, checks_service.make_doc(own, text), peers)

    judged = [i for i in result["items"] if i["label"] != "cant_judge"]
    if judged:
        result["wording"] = sum(i["label"] == "fair" for i in judged) / len(judged)
    if result["key_facts"]:
        result["completeness"] = sum(f["status"] == "included" for f in result["key_facts"]) / len(result["key_facts"])
    parts = {k: result[k] for k in ("wording", "completeness") if result[k] is not None}
    if not parts:
        return result | {"note": f"Sources don't describe enough of the same things to compare ({MIN_AGREE} must agree)."}
    score = sum(parts.values()) / len(parts)
    notes = [f"Compared with {len(peers)} sources."]
    if len(parts) == 1:
        notes.append(f"Based on {next(iter(parts))} only: the other part could not be judged.")
    return result | {"score": score, "note": " ".join(notes),
                     "label": "Straight" if score >= 0.8 else "Somewhat slanted" if score >= 0.5 else "Heavily slanted"}


# ---------- the whole pipeline ----------

def run_pipeline(url: str) -> dict:
    t0 = time.time()
    progress.part(8)
    article = read_article(*fetch_page(url))
    progress.part(18)
    claims, political = pick_claims(article)
    progress.part(40)
    query, pool = checks_service.search_story(checks_service.search_terms(f"{article['title']}. {claims[0]}"),
                                             published=article["published"])
    progress.part(60)
    docs = find_sources(article, claims[0], pool)
    progress.part(75)
    accuracy, evidence = score_claims(claims, docs)
    progress.part(88)

    claim_vec = ml.get().emb.encode(claims[0], convert_to_tensor=True)
    if political:
        summary, meter = checks_service.points_and_meter(f"{article['title']}\n{article['text']}", docs)
    else:
        summary, meter = key_facts(docs, claim_vec), None
    progress.part(97)
    framing = check_framing(article, docs, summary["facts"], claim_vec)
    progress.part(100)
    return {
        "claim": claims[0], "fact": claims[0], "opinion": None, "query": query,
        "truth": accuracy["truth"], "confidence": accuracy["confidence"], "claims": accuracy["claims"],
        "political": political, "meter": meter,
        "summary": summary, "framing": framing, "evidence": evidence,
        "article": {k: article[k] for k in ("url", "title", "outlet", "published")},
        "article_text": article["text"],
        "factchecks": [f.model_dump() for f in news_clients.google_factchecks(claims[0])],
        "took_seconds": round(time.time() - t0, 1),
    }


async def check_link(url: str) -> dict:
    r = await asyncio.to_thread(run_pipeline, url)  # downloads, models and Groq block: keep them off the event loop
    return checks_service.make_result(r, input_type="link", raw_text=r["article_text"])
