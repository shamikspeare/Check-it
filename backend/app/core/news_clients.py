import httpx
from pydantic import BaseModel

from app.core import progress
from app.core.config import settings
from app.core.errors import UpstreamError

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


def google_factchecks(query: str, page_size: int = 3) -> list[FactCheck]:
    """Verdicts already published by professional fact-checkers."""
    progress.step("Looking for published fact-checks")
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
