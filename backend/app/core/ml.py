"""Loads the three models once at startup and keeps them in memory (on the GPU when there is one)."""
import logging
from dataclasses import dataclass

import torch
from sentence_transformers import SentenceTransformer
from transformers import AutoModelForSequenceClassification, AutoTokenizer, Pipeline, pipeline

NLI_NAME = "MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli"
EMB_NAME = "sentence-transformers/all-MiniLM-L6-v2"
BIAS_NAME = "Juanillaberia/political-news-bias-classifier"
# The model config only names its outputs label_0..label_2. Its model card lists the labels as
# left, center, right, so output 0 = left, 1 = center, 2 = right (same order the Colab version assumed).
BIAS_LEFT, BIAS_RIGHT = 0, 2

log = logging.getLogger(__name__)


@dataclass
class Models:
    nli: Pipeline  # DeBERTa: does a passage support, contradict or ignore the claim
    zs: Pipeline  # the same DeBERTa reused for zero-shot topic detection
    emb: SentenceTransformer  # MiniLM: meaning similarity
    bias_tok: AutoTokenizer
    bias_model: AutoModelForSequenceClassification  # Longformer: left / center / right
    left: int  # index of the "left" label in the bias model output
    right: int


_models: Models | None = None


def load_models() -> None:
    global _models
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        log.warning("No GPU found: models run on CPU and each check will take minutes")

    nli = pipeline("text-classification", model=NLI_NAME, top_k=None, device=device)
    zs = pipeline("zero-shot-classification", model=nli.model, tokenizer=nli.tokenizer, device=device)
    emb = SentenceTransformer(EMB_NAME, device=device)

    bias_tok = AutoTokenizer.from_pretrained(BIAS_NAME)
    bias_model = AutoModelForSequenceClassification.from_pretrained(BIAS_NAME).to(device).eval()
    if bias_model.config.num_labels != 3:
        raise RuntimeError(f"Bias model has {bias_model.config.num_labels} outputs, expected 3 (left, center, right)")

    _models = Models(
        nli=nli, zs=zs, emb=emb, bias_tok=bias_tok, bias_model=bias_model,
        left=BIAS_LEFT, right=BIAS_RIGHT,
    )
    log.info("Models loaded on %s", device)


def get() -> Models:
    if _models is None:
        raise RuntimeError("Models are not loaded: load_models() must run at startup")
    return _models
