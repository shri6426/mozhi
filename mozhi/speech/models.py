"""Model catalogue and downloaded-model detection.

One-time online step: model download. Dictation itself never needs network.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..platform.paths import models_dir


@dataclass(frozen=True)
class ModelEntry:
    id: str
    name: str
    size_mb: int
    language: str  # "en" or "multi"
    recommended: bool = False
    speed: str = "Balanced"
    accuracy: str = "Good"
    notes: str = ""


MODEL_CATALOG: dict[str, ModelEntry] = {
    "tiny.en": ModelEntry(
        "tiny.en", "Tiny English", 75, "en", False,
        "Fastest", "Basic", "Best for very old CPUs; lower accuracy on slang.",
    ),
    "base.en": ModelEntry(
        "base.en", "Base English", 142, "en", False,
        "Very fast", "Good", "Lightweight default for quick everyday dictation.",
    ),
    "small.en": ModelEntry(
        "small.en", "Small English", 464, "en", True,
        "Fast", "High", "Sweet spot for casual English, accents & technical words.",
    ),
    "distil-small.en": ModelEntry(
        "distil-small.en", "Distil-Small English", 332, "en", False,
        "Very fast", "High", "Distilled model — faster than small.en with near-equal accuracy.",
    ),
    "medium.en": ModelEntry(
        "medium.en", "Medium English", 1530, "en", False,
        "Moderate", "Very high", "Excellent English accuracy; best on fast CPUs or GPU.",
    ),
    "distil-medium.en": ModelEntry(
        "distil-medium.en", "Distil-Medium English", 790, "en", False,
        "Fast", "Very high", "Great accuracy-to-speed ratio for English dictation.",
    ),
    "tiny": ModelEntry(
        "tiny", "Tiny Multilingual", 75, "multi", False,
        "Fastest", "Basic", "Multi-language ultra-lightweight model.",
    ),
    "base": ModelEntry(
        "base", "Base Multilingual", 145, "multi", False,
        "Very fast", "Good", "Multi-language everyday dictation.",
    ),
    "small": ModelEntry(
        "small", "Small Multilingual", 466, "multi", False,
        "Fast", "High", "Reliable multi-language dictation (Hinglish, UK/US, etc.).",
    ),
    "medium": ModelEntry(
        "medium", "Medium Multilingual", 1530, "multi", False,
        "Moderate", "Very high", "Strong multi-language & accented English accuracy.",
    ),
    "large-v3-turbo": ModelEntry(
        "large-v3-turbo", "Large v3 Turbo", 1620, "multi", False,
        "Moderate", "Best", "Near-Whisper-Large accuracy at much higher speed (GPU ideal).",
    ),
}

# Verified mapping from faster_whisper.utils._MODELS
_REPO_MAP: dict[str, str] = {
    "distil-small.en": "Systran/faster-distil-whisper-small.en",
    "distil-medium.en": "Systran/faster-distil-whisper-medium.en",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}
_REPO_PREFIX = "Systran/faster-whisper-"


def list_models() -> list[ModelEntry]:
    return list(MODEL_CATALOG.values())


def get_model_entry(model_id: str) -> ModelEntry | None:
    return MODEL_CATALOG.get(model_id)


def model_path(model_id: str) -> Path:
    """Hugging Face cache directory faster-whisper uses for `model_id`."""
    if "/" in model_id:
        repo = model_id
    else:
        repo = _REPO_MAP.get(model_id, _REPO_PREFIX + model_id)
    return models_dir() / ("models--" + repo.replace("/", "--"))


_REQUIRED_MODEL_FILES = ("model.bin", "config.json", "tokenizer.json")
_VOCABULARY_FILES = ("vocabulary.txt", "vocabulary.json")


def _is_complete_snapshot(snap: Path) -> bool:
    """True when a snapshot has every file faster-whisper needs to load it."""
    try:
        for name in _REQUIRED_MODEL_FILES:
            p = snap / name
            if not p.is_file() or p.stat().st_size <= 0:
                return False
        # Whisper tokenizers ship either vocabulary.txt (most models) or
        # vocabulary.json; a snapshot missing both fails at load time.
        return any(
            (snap / name).is_file() and (snap / name).stat().st_size > 0
            for name in _VOCABULARY_FILES
        )
    except OSError:
        return False


def is_downloaded(model_id: str) -> bool:
    snapshots = model_path(model_id) / "snapshots"
    if not snapshots.is_dir():
        return False
    try:
        return any(
            snap.is_dir() and _is_complete_snapshot(snap)
            for snap in snapshots.iterdir()
        )
    except OSError:
        return False


__all__ = [
    "ModelEntry",
    "MODEL_CATALOG",
    "list_models",
    "get_model_entry",
    "model_path",
    "is_downloaded",
]
