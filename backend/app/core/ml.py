"""Loads the models (MiniLM, the EasyOCR reader and the sound classifier) once at startup and keeps them in memory (on the GPU when there is one)."""
import logging
from dataclasses import dataclass

import easyocr
import torch
from sentence_transformers import SentenceTransformer
from transformers import ASTForAudioClassification, AutoFeatureExtractor

EMB_NAME = "sentence-transformers/all-MiniLM-L6-v2"
SOUND_NAME = "MIT/ast-finetuned-audioset-10-10-0.4593"  # says what a sound is: speech, singing, music...
SOUND_RATE = 16000  # samples per second the sound classifier expects
SPEECH_SOUNDS = ["Speech", "Male speech, man speaking", "Female speech, woman speaking",
                 "Child speech, kid speaking", "Conversation", "Narration, monologue"]
SINGING_SOUNDS = ["Singing", "Male singing", "Female singing", "Child singing", "Synthetic singing", "Choir", "Rapping"]

log = logging.getLogger(__name__)


@dataclass
class Models:
    emb: SentenceTransformer  # MiniLM: meaning similarity
    ocr: easyocr.Reader  # reads text from screenshots (English)
    sound_fe: AutoFeatureExtractor
    sound_model: ASTForAudioClassification
    speech_ids: list[int]  # the sound classifier's outputs that mean talking
    singing_ids: list[int]  # ... and singing or rapping


_models: Models | None = None


def load_models() -> None:
    global _models
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        log.warning("No GPU found: models run on CPU and each check will take minutes")

    emb = SentenceTransformer(EMB_NAME, device=device)

    ocr = easyocr.Reader(["en"], gpu=device == "cuda")

    sound_fe = AutoFeatureExtractor.from_pretrained(SOUND_NAME)
    sound_model = ASTForAudioClassification.from_pretrained(SOUND_NAME).to(device).eval()
    labels = sound_model.config.label2id  # a missing name raises KeyError and stops the app

    _models = Models(
        emb=emb, ocr=ocr, sound_fe=sound_fe, sound_model=sound_model,
        speech_ids=[labels[n] for n in SPEECH_SOUNDS], singing_ids=[labels[n] for n in SINGING_SOUNDS],
    )
    log.info("Models loaded on %s", device)


def get() -> Models:
    if _models is None:
        raise RuntimeError("Models are not loaded: load_models() must run at startup")
    return _models
