"""Groq prompts and the JSON shape each reply must have."""
from pydantic import BaseModel

QUERY = (
    "Turn the user's claim into a news search query of 2 to 4 keywords: the most specific names, places and events only. "
    "Do not include words like 'no', 'not', 'fake' or opinions. Reply with the keywords only."
)

SPLIT = (
    "Split the user's text into (1) the checkable factual statement it contains, rewritten "
    "neutrally as one plain sentence, and (2) the opinion or interpretation, if any. "
    'Reply with JSON only: {"fact": "<sentence or empty>", "opinion": "<text or empty>"}'
)


class SplitReply(BaseModel):
    fact: str
    opinion: str


METER = (
    "You compare a user's text with news excerpts whose outlet lean is known "
    "(-1 = far left, 0 = center, +1 = far right). Place the user's text on the SAME scale by comparing "
    "its framing and word choice to the excerpts. Ignore the topic, judge the slant. "
    "A neutral factual statement scores 0. Only list phrases that are truly loaded or emotive; use [] if there are none. "
    "closest_outlets must be names from the excerpts. "
    'Reply with JSON only: {"score": <number from -1 to 1>, "closest_outlets": [<up to 2 outlet names>], '
    '"loaded_phrases": [<up to 3 phrases from the user text>]}'
)


class MeterReply(BaseModel):
    score: float
    closest_outlets: list[str]
    loaded_phrases: list[str]


SUMMARY = (
    "You write an unbiased news report using ONLY the source excerpts given, labelled S1, S2, ...\n"
    "Return 3 to 5 key facts. For each fact give: a short neutral paraphrase, the ID of the ONE source it "
    "comes from, and an exact quote of 5 to 25 words copied word for word from that source that proves it. "
    "Every number in a fact must appear in its source. Never add anything that is not in the excerpts. "
    "If sources give different numbers, use the newest source.\n"
    'Reply with JSON only: {"facts": [{"text": "...", "source": "S1", "quote": "..."}]}'
)


class SummaryFactReply(BaseModel):
    text: str
    source: str
    quote: str


class SummaryReply(BaseModel):
    facts: list[SummaryFactReply]
