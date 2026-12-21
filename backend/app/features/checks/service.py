"""Checks a claim with the v1.2 Colab pipeline, saves the result, and reads saved results back."""
import asyncio
import csv
import re
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import torch
import trafilatura
from sentence_transformers import util
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import groq_client, ml, news_clients
from app.core.errors import NotFoundError
from app.core.news_clients import Article
from app.db_models import Check, Source
from app.features.checks import prompts

# ---------- AllSides outlet ratings: outlet name -> lean from -1 (left) to +1 (right) ----------

BIAS_NUM = {"left": -1.0, "left-center": -0.5, "center": 0.0, "right-center": 0.5, "right": 1.0}
ALIASES = {"yahooentertainment": "yahoonews"}  # NewsAPI name -> AllSides name


def outlet_key(name: str) -> str:
    """'ABC News (Online)' / 'Abcnews.com' -> 'abcnews'"""
    name = re.sub(r"\(.*?\)", "", name.lower()).replace(".com", "")
    return re.sub(r"[^a-z0-9]", "", name)


def _load_outlets() -> dict[str, float]:
    with Path(__file__).with_name("allsides.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    outlets = {outlet_key(r["name"]): BIAS_NUM[r["bias"]] for r in rows if r["bias"] in BIAS_NUM}
    for alias, real in ALIASES.items():
        if real in outlets:
            outlets[alias] = outlets[real]
    return outlets


OUTLETS = _load_outlets()


def outlet_lean(outlet: str) -> float | None:
    """Lean of an outlet, or None when AllSides does not rate it."""
    key = outlet_key(outlet)
    if key in OUTLETS:
        return OUTLETS[key]
    for k, v in OUTLETS.items():  # "al jazeera" matches "al jazeera english"
        if len(k) >= 5 and (k in key or key in k):
            return v
    return None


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

def search_news(query: str, n: int = 10) -> list[Article]:
    """NewsAPI search; with no results, drops the last keyword and retries (down to 2 keywords)."""
    words = query.split()
    while True:
        articles = news_clients.search_news(" ".join(words), page_size=n)
        if articles or len(words) <= 2:
            return articles
        words = words[:-1]


def pick_articles(articles: list[Article], k: int = 6, per_outlet: int = 2) -> list[Article]:
    """At most 2 articles per outlet and 6 in total, so one outlet cannot dominate."""
    seen, out = defaultdict(int), []
    for a in articles:
        if seen[a.outlet] < per_outlet:
            seen[a.outlet] += 1
            out.append(a)
        if len(out) == k:
            break
    return out


def get_full_text(url: str) -> str | None:
    """Full article text, or None when the site blocks downloads (the source is then marked headline only)."""
    html = trafilatura.fetch_url(url)
    return trafilatura.extract(html) if html else None


def chunks(text: str, size: int = 4) -> list[str]:
    """Groups of 4 sentences."""
    sents = re.split(r"(?<=[.!?])\s+", text)
    return [" ".join(sents[i:i + size]) for i in range(0, len(sents), size)]


# ---------- truth score ----------

def check_claim(fact: str, query: str) -> dict:
    """MiniLM picks each article's 3 chunks closest to the fact, DeBERTa judges them, weighted votes give the scores."""
    m = ml.get()
    arts = pick_articles(search_news(query))
    with ThreadPoolExecutor(8) as ex:  # download all pages at the same time
        texts = list(ex.map(lambda a: get_full_text(a.url), arts))

    fact_vec = m.emb.encode(fact, convert_to_tensor=True)
    votes, evidence = {"support": 0.0, "refute": 0.0, "neutral": 0.0}, []
    for a, full in zip(arts, texts):
        cs = chunks(full or f"{a.title}. {a.description or ''}")
        if len(cs) > 3:
            sims = util.cos_sim(fact_vec, m.emb.encode(cs, convert_to_tensor=True))[0]
            cs = [cs[i] for i in sims.topk(3).indices.tolist()]
        outs = m.nli([{"text": c, "text_pair": fact} for c in cs], batch_size=8, truncation=True)
        scored = [({o["label"]: o["score"] for o in out}, c) for out, c in zip(outs, cs)]
        s, passage = max(scored, key=lambda x: max(x[0]["entailment"], x[0]["contradiction"]))

        verdict = "support" if s["entailment"] > 0.7 else "refute" if s["contradiction"] > 0.7 else "neutral"
        votes[verdict] += weight(a)
        evidence.append({"article": a, "verdict": verdict, "passage": passage, "full_text": full})

    decisive = votes["support"] + votes["refute"]
    truth = None if decisive == 0 else votes["support"] / decisive
    total = sum(weight(a) for a in arts)
    confidence = 0.0 if not arts else max(votes["support"], votes["refute"]) / total
    return {"truth": truth, "confidence": confidence, "evidence": evidence}


# ---------- political detector and meter ----------

TOPICS = ["politics or government", "sports", "natural disaster or accident",
          "crime", "business or economy", "science or health", "entertainment"]


def is_political(claim: str, evidence: list[dict], threshold: float = 0.5) -> tuple[bool, str, float]:
    """Zero-shot topics on the claim plus a snippet of the best article (short claims alone are misjudged)."""
    best = next((e for e in evidence if e["verdict"] != "neutral"), evidence[0] if evidence else None)
    snippet = best["passage"][:500] if best else ""
    out = ml.get().zs(f"{claim}. {snippet}", TOPICS, hypothesis_template="This text is about {}.", multi_label=True)
    scores = dict(zip(out["labels"], out["scores"]))
    p = scores["politics or government"]
    return p >= threshold, max(scores, key=scores.get), round(p, 2)


def model_lean(text: str) -> float:
    """Bias classifier: -1 = left ... +1 = right."""
    m = ml.get()
    enc = m.bias_tok(text, truncation=True, max_length=1024, return_tensors="pt").to(m.bias_model.device)
    with torch.no_grad():
        p = torch.softmax(m.bias_model(**enc).logits[0], dim=-1)
    return (p[m.right] - p[m.left]).item()


ZONES = [(-0.75, "Far left"), (-0.5, "Left"), (-0.2, "Lean left"), (0.2, "Center"),
         (0.5, "Lean right"), (0.75, "Right"), (1.01, "Far right")]


def zone(x: float) -> str:
    return next(name for cut, name in ZONES if x < cut)


SIDE_DOMAINS = {
    "right": "foxnews.com,nypost.com,washingtonexaminer.com,dailywire.com,breitbart.com,washingtontimes.com",
    "left": "msnbc.com,huffpost.com,theguardian.com,vox.com,motherjones.com,thedailybeast.com",
}


def balanced_sources(query: str, per_side: int = 3, pool: int = 40) -> dict[str, list[tuple[Article, float]]]:
    """Up to 3 rated articles each from left, center and right; a missing side is searched on its own outlets."""
    buckets = {"left": [], "center": [], "right": []}

    for a in search_news(query, n=pool):  # one search, sorted into sides by AllSides rating
        lean = outlet_lean(a.outlet)
        if lean is None:
            continue
        side = "left" if lean < -0.25 else "right" if lean > 0.25 else "center"
        if len(buckets[side]) < per_side:
            buckets[side].append((a, lean))
    for side, domains in SIDE_DOMAINS.items():  # a side is missing: search that side's outlets directly
        if buckets[side]:
            continue
        for a in news_clients.search_news(query, page_size=10, domains=domains):
            lean = outlet_lean(a.outlet)
            if lean is not None and len(buckets[side]) < per_side:
                buckets[side].append((a, lean))
    return buckets


def excerpt(a: Article) -> str:
    return f"{a.title}. {(a.description or '')[:250]}"


def relative_lean(text: str, items: list[tuple[Article, float]], temp: float = 0.05) -> float:
    """Signal A: the text takes the lean of the anchor articles it sounds most like (low temperature)."""
    m = ml.get()
    sims = util.cos_sim(m.emb.encode(text, convert_to_tensor=True),
                        m.emb.encode([excerpt(a) for a, _ in items], convert_to_tensor=True))[0]
    w = torch.softmax(sims / temp, dim=0)
    return float(sum(w[i] * items[i][1] for i in range(len(items))))


def anchored_llm_lean(claim: str, items: list[tuple[Article, float]]) -> prompts.MeterReply:
    """Signal B: Groq places the claim on the same scale as the labelled anchor articles."""
    ex = "\n".join(f"[{a.outlet} | lean {lean:+.1f}] {excerpt(a)}" for a, lean in items)
    reply = groq_client.ask_json(prompts.METER, f"Excerpts:\n{ex}\n\nUser text: {claim}", prompts.MeterReply)
    reply.score = max(-1.0, min(1.0, reply.score))
    return reply


def claim_meter(claim: str, query: str, opinion: str) -> dict:
    """Political meter on the claim's own wording: core (signal A + classifier) blended with signal B."""
    b = balanced_sources(query)
    items = [x for side in b.values() for x in side]
    sides = [s for s in b if b[s]]
    clf = model_lean(claim)
    if len(items) < 3 or len(sides) < 2:  # no anchors on different sides
        return {"score": round(clf, 2), "label": zone(clf), "sides": sides, "signals": {"classifier": round(clf, 2)},
                "note": "too few balanced sources: classifier only (low confidence)"}

    both = "left" in sides and "right" in sides
    a_score = relative_lean(opinion or claim, items) if both else None  # compare the slanted part, not shared facts
    w = 0.3 if len(claim.split()) >= 100 else 0.0  # classifier only trusted on long texts
    core = (1 - w) * a_score + w * clf if both else clf

    llm = anchored_llm_lean(claim, items)
    final = 0.5 * core + 0.5 * llm.score if both else 0.3 * core + 0.7 * llm.score
    known = {a.outlet for a, _ in items}
    return {
        "score": round(final, 2), "label": zone(final), "sides": sides,
        "signals": {"A_relative": None if a_score is None else round(a_score, 2),
                    "classifier": round(clf, 2), "B_anchored_llm": round(llm.score, 2)},
        "closest": [c for c in llm.closest_outlets if c in known],  # no invented outlets
        "phrases": llm.loaded_phrases,
        "note": "core and LLM disagree: low confidence" if abs(core - llm.score) > 0.6 else "core and LLM agree",
    }


# ---------- Groq: query, fact/opinion split, verified summary ----------

def make_query(fact: str) -> str:
    return groq_client.ask(prompts.QUERY, fact)


def split_claim(text: str) -> tuple[str, str]:
    """(fact, opinion). With no checkable fact, the whole text is checked, as in the Colab version."""
    reply = groq_client.ask_json(prompts.SPLIT, text, prompts.SplitReply)
    return reply.fact or text, reply.opinion


def _norm_text(t: str) -> str:
    t = t.lower().replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", t).strip()


def _nums(t: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)*", t))


def summarize(evidence: list[dict]) -> dict:
    """3-5 facts from the newest sources; each kept only if its quote and every number are found in its source."""
    if not evidence:
        return {"facts": [], "dropped": []}
    ev = sorted(evidence, key=lambda e: e["article"].published_at or "", reverse=True)[:6]
    src = {f"S{i + 1}": e for i, e in enumerate(ev)}
    text = {k: (e["full_text"] or e["passage"])[:700] for k, e in src.items()}
    excerpts = "\n".join(f"[{k}] {text[k]}" for k in src)
    reply = groq_client.ask_json(prompts.SUMMARY, f"Source excerpts:\n{excerpts}", prompts.SummaryReply)

    facts, dropped = [], []
    for f in reply.facts:
        if f.source not in src:
            dropped.append({"text": f.text, "reason": "unknown source"})
            continue
        q_words = re.findall(r"[a-z0-9']+", _norm_text(f.quote))
        s_words = set(re.findall(r"[a-z0-9']+", _norm_text(text[f.source])))
        quote_ok = len(q_words) >= 5 and sum(w in s_words for w in q_words) / len(q_words) >= 0.9
        nums_ok = _nums(f.text) <= _nums(text[f.source])
        if quote_ok and nums_ok:
            a = src[f.source]["article"]
            facts.append({"text": f.text, "outlet": a.outlet, "date": (a.published_at or "")[:10]})
        else:
            dropped.append({"text": f.text, "reason": "quote not found" if not quote_ok else "number not in source"})
    return {"facts": facts, "dropped": dropped}


# ---------- the whole pipeline ----------

def run_pipeline(claim: str) -> dict:
    t0 = time.time()
    fact, opinion = split_claim(claim)
    query = make_query(fact)
    factchecks = news_clients.google_factchecks(fact)
    res = check_claim(fact, query)
    political, topic, politics_score = is_political(claim, res["evidence"])
    meter = claim_meter(claim, query, opinion) if political else None
    return {
        "claim": claim, "fact": fact, "opinion": opinion or None, "query": query,
        "truth": res["truth"], "confidence": res["confidence"],
        "topic": topic, "politics_score": politics_score, "political": political, "meter": meter,
        "summary": summarize(res["evidence"]),
        "factchecks": [f.model_dump() for f in factchecks],
        "evidence": res["evidence"],
        "took_seconds": round(time.time() - t0, 1),
    }


# ---------- saving and reading ----------

def _published(a: Article) -> date | None:
    return date.fromisoformat(a.published_at[:10]) if a.published_at else None


def _to_result(c: Check) -> dict:
    return {
        "id": c.id, "claim": c.claim, "fact": c.fact, "opinion": c.opinion, "query": c.query,
        "truth": c.truth, "confidence": c.confidence, "topic": c.topic,
        "politics_score": c.politics_score, "political": c.political, "meter": c.meter_details,
        "summary": c.summary, "factchecks": c.factchecks, "took_seconds": c.took_seconds, "created_at": c.created_at,
        "sources": [{"outlet": s.outlet, "title": s.title, "url": s.url, "published": s.published,
                     "verdict": s.verdict, "passage": s.passage, "headline_only": s.headline_only}
                    for s in c.sources],
    }


async def create_check(session: AsyncSession, claim: str) -> dict:
    r = await asyncio.to_thread(run_pipeline, claim)  # models and HTTP calls are blocking: keep them off the event loop
    check = Check(
        claim=r["claim"], fact=r["fact"], opinion=r["opinion"], query=r["query"],
        truth=r["truth"], confidence=r["confidence"], topic=r["topic"],
        politics_score=r["politics_score"], political=r["political"],
        meter_score=r["meter"]["score"] if r["meter"] else None,
        meter_label=r["meter"]["label"] if r["meter"] else None,
        meter_details=r["meter"], summary=r["summary"], factchecks=r["factchecks"], took_seconds=r["took_seconds"],
        sources=[Source(outlet=e["article"].outlet, title=e["article"].title, url=e["article"].url,
                        published=_published(e["article"]), verdict=e["verdict"], passage=e["passage"],
                        headline_only=e["full_text"] is None)
                 for e in r["evidence"]],
    )
    session.add(check)
    await session.commit()
    return await get_check(session, check.id)


async def get_check(session: AsyncSession, check_id: uuid.UUID) -> dict:
    check = await session.scalar(select(Check).options(selectinload(Check.sources)).where(Check.id == check_id)
                                 .execution_options(populate_existing=True))
    if check is None:
        raise NotFoundError(f"No check with id {check_id}")
    return _to_result(check)


async def list_checks(session: AsyncSession, limit: int) -> list[dict]:
    rows = await session.scalars(select(Check).order_by(Check.created_at.desc()).limit(limit))
    return [{"id": c.id, "claim": c.claim, "truth": c.truth, "confidence": c.confidence,
             "political": c.political, "created_at": c.created_at} for c in rows]
