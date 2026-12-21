import httpx
from pydantic import BaseModel

from app.core.config import settings
from app.core.errors import UpstreamError

NEWSAPI_URL = "https://newsapi.org/v2/everything"
FACTCHECK_URL = "https://factchecktools.googleapis.com/v1alpha1/claims:search"

_http = httpx.Client(timeout=15)


class Article(BaseModel):
    outlet: str
    title: str
    description: str | None
    url: str
    published_at: str | None


class FactCheck(BaseModel):
    publisher: str
    rating: str
    url: str


def search_news(query: str, page_size: int, domains: str | None = None) -> list[Article]:
    """NewsAPI search, most relevant first. Articles NewsAPI marks as removed are skipped."""
    params = {"q": query, "language": "en", "pageSize": page_size, "sortBy": "relevancy",
              "apiKey": settings.newsapi_key}
    if domains:
        params["domains"] = domains
    body = _http.get(NEWSAPI_URL, params=params).json()
    if body.get("status") != "ok":
        raise UpstreamError(f"NewsAPI: {body.get('message')}")
    return [
        Article(outlet=a["source"]["name"], title=a["title"], description=a.get("description"),
                url=a["url"], published_at=a.get("publishedAt"))
        for a in body["articles"]
        if a.get("title") and a["title"] != "[Removed]"
    ]


def google_factchecks(query: str, page_size: int = 3) -> list[FactCheck]:
    """Verdicts already published by professional fact-checkers."""
    r = _http.get(FACTCHECK_URL, params={"query": query, "pageSize": page_size,
                                         "key": settings.google_factcheck_api_key})
    if r.status_code != 200:
        raise UpstreamError(f"Google Fact Check: HTTP {r.status_code} {r.text[:200]}")
    out = []
    for claim in r.json().get("claims", []):
        review = claim["claimReview"][0]
        publisher = review["publisher"].get("name") or review["publisher"]["site"]
        out.append(FactCheck(publisher=publisher, rating=review["textualRating"], url=review["url"]))
    return out
