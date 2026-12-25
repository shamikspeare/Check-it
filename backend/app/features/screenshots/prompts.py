"""Groq prompt for picking the claim out of OCR lines, and the JSON shape its reply must have."""
from typing import Literal

from pydantic import BaseModel

EXTRACT = (
    "You get the text lines an OCR engine read from a phone screenshot (a tweet, news card, post or forwarded "
    "message), numbered [1], [2], ... in reading order.\n"
    "Pick the line numbers that together form the MAIN claim, headline or post text the screenshot is about. "
    "A sentence wrapped over several lines needs all of those lines.\n"
    "Never pick: usernames, @handles, display names, timestamps, like/view/share/reply counts, buttons "
    "(Follow, Reply, Share), app or site menus, ads, or comments below the main post.\n"
    "You only choose line numbers; never rewrite, fix, translate or add text.\n"
    "has_claim is false if no line states something that can be checked as true or false.\n"
    "language is \"en\" if the picked lines are English, otherwise \"other\".\n"
    'Reply with JSON only: {"keep": [<line numbers>], "has_claim": true|false, "language": "en"|"other"}'
)


class ExtractReply(BaseModel):
    keep: list[int]
    has_claim: bool
    language: Literal["en", "other"]
