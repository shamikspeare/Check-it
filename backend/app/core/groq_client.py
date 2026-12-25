import logging
import re
from typing import TypeVar

import groq
from pydantic import BaseModel, ValidationError

from app.core import progress
from app.core.config import settings
from app.core.errors import UpstreamError

log = logging.getLogger("uvicorn.error")

MODEL = "openai/gpt-oss-120b"
WHISPER_MODEL = "whisper-large-v3-turbo"
_client = groq.Groq(api_key=settings.groq_api_key, max_retries=4)  # on a rate limit it waits as long as Groq says, then retries

T = TypeVar("T", bound=BaseModel)


class Segment(BaseModel):
    text: str
    avg_logprob: float  # closer to 0 = Whisper is surer of the words
    no_speech_prob: float  # closer to 1 = music or silence
    compression_ratio: float  # high = the same words over and over, which Whisper makes up on music


class Transcript(BaseModel):
    language: str
    segments: list[Segment]


def ask(system: str, user: str, temperature: float = 0.2, effort: str = "medium") -> str:
    """One chat call. Returns the reply text. effort: how long the model thinks first. Its thinking and its reply share one token limit."""
    progress.stop_if_cancelled()  # a cancelled check must not cost another request
    try:
        r = _client.chat.completions.create(
            model=MODEL, temperature=temperature, reasoning_effort=effort,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
    except groq.APIError as e:
        raise UpstreamError(f"Groq: {e}") from e
    if r.choices[0].finish_reason != "stop":
        log.warning("Groq stopped early (%s) after %s tokens", r.choices[0].finish_reason, r.usage.completion_tokens)
    return (r.choices[0].message.content or "").strip()


def ask_json(system: str, user: str, reply_model: type[T], temperature: float = 0.2, effort: str = "medium") -> T:
    """One chat call whose reply must be JSON matching reply_model. A broken reply is asked for once more, with less thinking
    because long thinking can leave no room for the answer. Then it raises."""
    for last_try in (False, True):
        raw = ask(system, user, temperature, effort="low" if last_try else effort)
        match = re.search(r"\{.*\}", raw, re.S)
        try:
            return reply_model.model_validate_json(match.group(0) if match else raw)
        except ValidationError as e:
            log.warning("Groq reply did not match %s, it ends with: %s", reply_model.__name__, raw[-200:])
            if last_try:
                raise UpstreamError(f"Groq reply did not match {reply_model.__name__}: {e}") from e


def transcribe(audio: bytes, filename: str) -> Transcript:
    """Speech to text with Whisper. The filename's extension tells Groq the audio format."""
    progress.stop_if_cancelled()
    try:
        r = _client.audio.transcriptions.create(
            model=WHISPER_MODEL, file=(filename, audio), response_format="verbose_json", temperature=0)
    except groq.APIError as e:
        raise UpstreamError(f"Groq Whisper: {e}") from e
    try:
        return Transcript.model_validate(r.model_dump())
    except ValidationError as e:
        raise UpstreamError(f"Groq Whisper reply did not match Transcript: {e}") from e
