"""Checks a screenshot: validate the image, read it with EasyOCR, pick the claim, run the v1 check.

Guardrail: Groq only picks line numbers; the claim is built by code from the OCR lines word for word,
so the LLM can never rewrite, translate or add text.
"""
import asyncio
import io

import numpy as np
from PIL import Image, UnidentifiedImageError

from app.core import groq_client, ml, progress
from app.core.errors import InvalidInputError, UpstreamError
from app.features.checks import service as checks_service
from app.features.screenshots import prompts

MAX_IMAGE_BYTES = 8 * 1024 * 1024
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}

MIN_BOX_CONF = 0.4  # OCR boxes below this are treated as noise and dropped
MIN_CLAIM_CONF = 0.6  # average confidence the picked lines need, else the image is too unclear
MAX_OCR_CHARS = 4000  # more text than this is a full page, not a screenshot of one claim
MIN_CLAIM_CHARS, MAX_CLAIM_CHARS = 10, 3000  # same limits as a typed claim


def extract_claim(ocr_lines: list[tuple[str, float]]) -> dict:
    """ocr_lines: (text, confidence 0..1) per OCR box, in reading order.

    Returns {"raw_text": all text OCR read, "claim": the picked lines joined verbatim, "kept": picked line numbers}.
    """
    raw_text = "\n".join(t.strip() for t, _ in ocr_lines if t.strip())

    lines = [(t.strip(), c) for t, c in ocr_lines if t.strip() and c >= MIN_BOX_CONF]
    if not lines:
        raise InvalidInputError("No readable text found in the image. Try a sharper screenshot.")
    if sum(len(t) for t, _ in lines) > MAX_OCR_CHARS:
        raise InvalidInputError("The image has too much text. Crop it to the headline or post you want checked.")

    numbered = "\n".join(f"[{i}] {t}" for i, (t, _) in enumerate(lines, start=1))
    reply = groq_client.ask_json(prompts.EXTRACT, numbered, prompts.ExtractReply, temperature=0)

    if not reply.has_claim:
        raise InvalidInputError("No checkable claim found in the image.")
    if reply.language != "en":
        raise InvalidInputError("Only English screenshots are supported for now.")
    if not reply.keep:
        raise UpstreamError("Groq said the image has a claim but picked no lines")
    bad = [n for n in reply.keep if not 1 <= n <= len(lines)]
    if bad:
        raise UpstreamError(f"Groq picked line numbers that don't exist: {bad}")

    kept = sorted(set(reply.keep))  # keep the screenshot's reading order
    picked = [lines[n - 1] for n in kept]
    avg_conf = sum(c for _, c in picked) / len(picked)
    if avg_conf < MIN_CLAIM_CONF:
        raise InvalidInputError("The text in the image is unclear. Try a sharper screenshot.")

    claim = " ".join(t for t, _ in picked)
    if not MIN_CLAIM_CHARS <= len(claim) <= MAX_CLAIM_CHARS:
        raise InvalidInputError(f"The claim found is {len(claim)} characters; it must be {MIN_CLAIM_CHARS} to {MAX_CLAIM_CHARS}.")

    return {"raw_text": raw_text, "claim": claim, "kept": kept}


def load_image(data: bytes) -> np.ndarray:
    """Bytes -> RGB pixel array. Anything that isn't a PNG/JPEG/WebP under 8 MB is rejected."""
    if not data:
        raise InvalidInputError("The uploaded file is empty.")
    if len(data) > MAX_IMAGE_BYTES:
        raise InvalidInputError("The image is larger than 8 MB.")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as e:
        raise InvalidInputError("The file is not a readable image.") from e
    if img.format not in ALLOWED_FORMATS:
        raise InvalidInputError(f"{img.format} images are not supported. Use PNG, JPEG or WebP.")
    return np.array(img.convert("RGB"))


def read_lines(pixels: np.ndarray) -> list[tuple[str, float]]:
    """EasyOCR boxes grouped into lines, top to bottom and left to right: (text, mean confidence)."""
    boxes = []
    for corners, text, conf in ml.get().ocr.readtext(pixels):
        ys, xs = [p[1] for p in corners], [p[0] for p in corners]
        boxes.append({"top": min(ys), "bottom": max(ys), "left": min(xs), "text": text, "conf": float(conf)})
    boxes.sort(key=lambda b: (b["top"], b["left"]))

    rows: list[list[dict]] = []
    for b in boxes:
        row = rows[-1] if rows else None
        # same line when the box's vertical middle falls inside the current row's first box
        if row and row[0]["top"] <= (b["top"] + b["bottom"]) / 2 <= row[0]["bottom"]:
            row.append(b)
        else:
            rows.append([b])
    lines = []
    for row in rows:
        row.sort(key=lambda b: b["left"])
        lines.append((" ".join(b["text"] for b in row), sum(b["conf"] for b in row) / len(row)))
    return lines


async def check_screenshot(data: bytes) -> dict:
    pixels = load_image(data)
    progress.part(10)
    progress.step("Reading the text in your snip")
    lines = await asyncio.to_thread(read_lines, pixels)  # OCR and Groq block: keep them off the event loop
    progress.part(16)
    progress.step("Finding the claim in it")
    picked = await asyncio.to_thread(extract_claim, lines)
    return await checks_service.create_check(picked["claim"], input_type="screenshot", raw_text=picked["raw_text"])
