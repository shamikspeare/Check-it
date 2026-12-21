import re
from typing import TypeVar

import groq
from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.core.errors import UpstreamError

MODEL = "openai/gpt-oss-120b"
_client = groq.Groq(api_key=settings.groq_api_key)

T = TypeVar("T", bound=BaseModel)


def ask(system: str, user: str) -> str:
    """One chat call. Returns the reply text."""
    try:
        r = _client.chat.completions.create(
            model=MODEL, temperature=0.2,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
    except groq.APIError as e:
        raise UpstreamError(f"Groq: {e}") from e
    return r.choices[0].message.content.strip()


def ask_json(system: str, user: str, reply_model: type[T]) -> T:
    """One chat call whose reply must be JSON matching reply_model. Anything else raises."""
    raw = ask(system, user)
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        raise UpstreamError(f"Groq reply had no JSON: {raw[:200]}")
    try:
        return reply_model.model_validate_json(match.group(0))
    except ValidationError as e:
        raise UpstreamError(f"Groq reply did not match {reply_model.__name__}: {e}") from e
