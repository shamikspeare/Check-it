"""Looks for news since the last check of a saved result and counts it together with the old votes.

Only runs when the user presses Recheck. With no new article it costs no Groq call, otherwise two or three.
"""
import asyncio
import time
import uuid
from datetime import UTC, datetime, timedelta

from app.core import groq_client, news_clients, news_scraper, progress
from app.core.news_clients import Article
from app.features.checks import service as checks_service
from app.features.links import service as links_service
from app.features.rechecks import prompts

OVERLAP = timedelta(days=1)  # search from the day before the last check: sitemaps only give days, and news can be listed late
MAX_AGE = timedelta(days=30)  # further back means too many sitemap files for one search
MAX_NEW = 6


def find_new_docs(r: dict, since: datetime) -> list[dict]:
    """Articles the user hasn't seen yet that are about the same story, one per outlet."""
    known = set(r["known_urls"])
    found = news_scraper.search(*checks_service.read_query(r["query"]), days=(since.date(), datetime.now(UTC).date()))
    pool = [a for a in found if a.url not in known]
    if r["article"]:  # an article can't confirm itself
        pool = [a for a in pool if not links_service.same_outlet(a, r["article"])]
    story = " ".join(c["text"] for c in r["claims"])[:1500]
    title = r["article"]["title"] if r["article"] else None
    candidates = checks_service.pick_articles(checks_service.closest_first(pool, story), k=checks_service.MAX_CANDIDATES)
    matched = checks_service.same_story(candidates, story, context=title)
    return checks_service.load_docs(checks_service.pick_articles(matched, k=MAX_NEW, per_outlet=1))


def add_votes(old: list[dict], new: list[dict]) -> list[dict]:
    """News changes: when an outlet's new article takes a side, it replaces that outlet's earlier votes."""
    changed = {checks_service.outlet_key(v["outlet"]) for v in new if v["verdict"] != "neutral"}
    return [v for v in old if checks_service.outlet_key(v["outlet"]) not in changed] + new


def score(claim: dict, votes: list[dict], is_link: bool) -> dict:
    """The claim with its votes counted again, by the same rules as the first check."""
    s = checks_service.vote([
        {"article": Article(outlet=v["outlet"], title="", description=None, url=v["url"],
                            published_at=v["published"].isoformat() if v["published"] else None),
         "verdict": v["verdict"]} for v in votes])
    if is_link and not links_service.is_verified(votes):
        s = {"truth": None, "confidence": 0.0}
    return claim | s | {"votes": votes}


def what_is_new(r: dict, evidence: list[dict]) -> dict:
    """1 to 4 updates, each proven by a quote, like the summary on the result card."""
    progress.step("Writing down what is new")
    src = {f"S{i}": e for i, e in enumerate(evidence, start=1)}
    text = {k: (e["full_text"] or e["near"])[:1000] for k, e in src.items()}
    excerpts = "\n".join(f"[{k}] {t}" for k, t in text.items())
    claim = " ".join(c["text"] for c in r["claims"])[:1500]
    report = "\n".join(r["report"])[:3000] or "(empty)"
    reply = groq_client.ask_json(prompts.UPDATES, f"CLAIM: {claim}\n\nEARLIER REPORT:\n{report}\n\nNEW SOURCES:\n{excerpts}",
                                 prompts.UpdatesReply)
    return checks_service.verify_facts(reply.facts, src, text)


def run_recheck(r: dict) -> dict:
    t0, now = time.time(), datetime.now(UTC)
    since = max(r["checked_at"].astimezone(UTC) - OVERLAP, now - MAX_AGE)
    progress.part(65)
    docs = find_new_docs(r, since)
    progress.part(85)
    is_link = r["input_type"] == "link"

    per_fact = checks_service.tag_facts([c["text"] for c in r["claims"]], docs)
    claims = [score(c, add_votes(c["votes"], checks_service.vote_rows(rows)), is_link) for c, rows in zip(r["claims"], per_fact)]
    totals = links_service.average_claims(claims) if is_link else checks_service.average_facts(claims)
    evidence = checks_service.strongest(per_fact)

    progress.part(100)
    known = set(r["known_urls"])
    factchecks = [f for f in news_clients.google_factchecks(r["claims"][0]["text"]) if f.url not in known]
    return {
        "id": uuid.uuid4(), "checked_at": now, **totals, "claims": claims,
        "updates": what_is_new(r, evidence) if evidence else {"facts": [], "dropped": []},
        "sources": checks_service.source_rows(evidence),
        "factchecks": [f.model_dump() for f in factchecks],
        "took_seconds": round(time.time() - t0, 1),
    }


async def recheck(r: dict) -> dict:
    return await asyncio.to_thread(run_recheck, r)  # downloads, models and Groq block: keep them off the event loop
