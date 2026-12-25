"""Checks the speech in a recording: reject music, transcribe with Whisper, pick the main claim, run the v1 check.

Guardrail: Groq only picks line numbers; the claim is built by code from the transcript word for word,
so the LLM can never rewrite, translate or add text.
"""
import asyncio
import io
import logging

import av
import numpy as np
import torch

from app.core import groq_client, ml, progress
from app.core.errors import InvalidInputError, UpstreamError
from app.core.groq_client import Transcript
from app.features.checks import service as checks_service
from app.features.voice import prompts

MAX_AUDIO_BYTES = 25 * 1024 * 1024  # Groq's free limit for one file
WEBM_MAGIC = b"\x1a\x45\xdf\xa3"  # first bytes of every WebM file, the format Chrome records in

MAX_NO_SPEECH = 0.6  # above this a segment is music or silence
MIN_LOGPROB = -1.0  # below this Whisper is guessing the words
MAX_COMPRESSION = 2.4  # above this the text repeats itself, a sign of made-up words
MIN_CLAIM_CHARS, MAX_CLAIM_CHARS = 10, 3000  # same limits as a typed claim

# Sound filter. The music score is never used, so news with background music passes.
WINDOW_SECONDS = 10  # the sound classifier listens to this much at a time
MIN_LAST_WINDOW_SECONDS = 3  # a shorter leftover at the end is ignored
MIN_SPEECH = 0.2  # a window counts as talking from this speech score (0 to 1), if speech also beats singing
MIN_TALKING_SHARE = 0.4  # reject the clip when fewer of its windows than this are talking

NO_CLAIM = {  # why there is nothing to check, by the kind of video
    "news": "No checkable claim found in the video.",
    "meme": "This looks like a meme or skit with nothing to fact-check.",
    "personal": "This is personal talk with nothing to fact-check.",
}

log = logging.getLogger("uvicorn.error")  # shows up in the backend terminal


def decode(data: bytes) -> np.ndarray:
    """WebM bytes -> one channel of samples at the sound classifier's rate."""
    try:
        with av.open(io.BytesIO(data)) as container:
            resampler = av.AudioResampler(format="flt", layout="mono", rate=ml.SOUND_RATE)
            frames = [out for frame in container.decode(audio=0) for out in resampler.resample(frame)]
            frames += resampler.resample(None)  # what is left inside the resampler
    except (av.FFmpegError, IndexError) as e:  # IndexError: the file has no audio track
        raise InvalidInputError("The recording could not be read.") from e
    if not frames:
        raise InvalidInputError("The recording is empty.")
    return np.concatenate([f.to_ndarray()[0] for f in frames])


def require_talking(samples: np.ndarray) -> None:
    """Rejects songs and music: enough of the clip must sound like someone talking."""
    m = ml.get()
    size = WINDOW_SECONDS * ml.SOUND_RATE
    windows = [samples[i:i + size] for i in range(0, len(samples), size)]
    if len(windows) > 1 and len(windows[-1]) < MIN_LAST_WINDOW_SECONDS * ml.SOUND_RATE:
        windows.pop()

    inputs = m.sound_fe(windows, sampling_rate=ml.SOUND_RATE, return_tensors="pt").to(m.sound_model.device)
    with torch.no_grad():
        probs = torch.sigmoid(m.sound_model(**inputs).logits)  # each sound is scored on its own
    scores = [(p[m.speech_ids].max().item(), p[m.singing_ids].max().item()) for p in probs]

    talking = sum(speech >= MIN_SPEECH and speech > singing for speech, singing in scores) / len(scores)
    log.info("Sound filter: talking in %.0f%% of the clip. (speech, singing) per window: %s",
             talking * 100, ", ".join(f"({a:.2f}, {b:.2f})" for a, b in scores))
    if talking < MIN_TALKING_SHARE:
        raise InvalidInputError("This sounds like music or a song, not someone talking.")


def clear_lines(transcript: Transcript) -> list[str]:
    """The transcript's lines without music, silence and guessed words."""
    lines = [s.text.strip() for s in transcript.segments
             if s.no_speech_prob <= MAX_NO_SPEECH and s.avg_logprob >= MIN_LOGPROB
             and s.compression_ratio <= MAX_COMPRESSION and s.text.strip()]
    if not lines:
        raise InvalidInputError("No clear speech found in the video.")
    if transcript.language.lower() not in ("en", "english"):
        raise InvalidInputError(f"Only English videos are supported for now. This one sounds like {transcript.language}.")
    return lines


def pick_claim(lines: list[str]) -> str:
    """The main claim, joined word for word from the lines Groq picked."""
    numbered = "\n".join(f"[{i}] {t}" for i, t in enumerate(lines, start=1))
    reply = groq_client.ask_json(prompts.EXTRACT, numbered, prompts.ExtractReply, temperature=0)

    log.info("Word filter: kind=%s, has_claim=%s", reply.kind, reply.has_claim)
    if reply.kind == "lyrics":
        raise InvalidInputError("These are song lyrics, not something to fact-check.")
    if not reply.has_claim:
        raise InvalidInputError(NO_CLAIM[reply.kind])
    if not reply.keep:
        raise UpstreamError("Groq said the video has a claim but picked no lines")
    bad = [n for n in reply.keep if not 1 <= n <= len(lines)]
    if bad:
        raise UpstreamError(f"Groq picked line numbers that don't exist: {bad}")

    claim = " ".join(lines[n - 1] for n in sorted(set(reply.keep)))
    if not MIN_CLAIM_CHARS <= len(claim) <= MAX_CLAIM_CHARS:
        raise InvalidInputError(f"The claim found is {len(claim)} characters; it must be {MIN_CLAIM_CHARS} to {MAX_CLAIM_CHARS}.")
    return claim


async def check_voice(data: bytes) -> dict:
    if not data:
        raise InvalidInputError("The recording is empty.")
    if len(data) > MAX_AUDIO_BYTES:
        raise InvalidInputError("The recording is larger than 25 MB.")
    if not data.startswith(WEBM_MAGIC):
        raise InvalidInputError("The recording is not a WebM file.")

    progress.part(5)
    progress.step("Listening to the recording")
    samples = await asyncio.to_thread(decode, data)
    await asyncio.to_thread(require_talking, samples)  # before Whisper, so music costs no Groq call

    progress.part(12)
    progress.step("Writing down what was said")
    transcript = await asyncio.to_thread(groq_client.transcribe, data, "tab.webm")  # Groq blocks: keep it off the event loop
    lines = clear_lines(transcript)
    progress.part(18)
    progress.step("Finding the claim in it")
    claim = await asyncio.to_thread(pick_claim, lines)
    text = " ".join(lines)
    return await checks_service.create_check(claim, input_type="voice", raw_text=text, meter_text=text)
