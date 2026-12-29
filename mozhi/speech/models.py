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


PARAKEET_ID = "parakeet-tdt-0.6b-v2"

MODEL_CATALOG: dict[str, ModelEntry] = {
    PARAKEET_ID: ModelEntry(
        PARAKEET_ID, "Parakeet English", 661, "en", True,
        "Very fast", "Best", "Fewest mistakes, and quickest on short dictations. Uses about 1 GB of memory.",
    ),
    "tiny.en": ModelEntry(
        "tiny.en", "Tiny English", 75, "en", False,
        "Fastest", "Basic", "For very old PCs.",
    ),
    "base.en": ModelEntry(
        "base.en", "Base English", 142, "en", False,
        "Very fast", "Good", "Light and quick for everyday dictation.",
    ),
    "small.en": ModelEntry(
        "small.en", "Small English", 464, "en", False,
        "Fast", "High", "Better with accents, slang and technical words.",
    ),
    "distil-small.en": ModelEntry(
        "distil-small.en", "Distil-Small English", 332, "en", False,
        "Very fast", "High", "Close to Small English, but quicker.",
    ),
    "medium.en": ModelEntry(
        "medium.en", "Medium English", 1530, "en", False,
        "Moderate", "Very high", "For fast PCs or an NVIDIA graphics card.",
    ),
    "distil-medium.en": ModelEntry(
        "distil-medium.en", "Distil-Medium English", 790, "en", False,
        "Fast", "Very high", "Close to Medium English, but quicker.",
    ),
    "tiny": ModelEntry(
        "tiny", "Tiny Multilingual", 75, "multi", False,
        "Fastest", "Basic", "For very old PCs. Expect mistakes in Indian languages.",
    ),
    "base": ModelEntry(
        "base", "Base Multilingual", 145, "multi", False,
        "Very fast", "Good", "Fine for European languages, weak in Indian ones.",
    ),
    "small": ModelEntry(
        "small", "Small Multilingual", 466, "multi", False,
        "Fast", "High", "The smallest one worth using for Tamil or Hindi.",
    ),
    "medium": ModelEntry(
        "medium", "Medium Multilingual", 1530, "multi", False,
        "Moderate", "Very high", "Noticeably better in Indian languages. Needs a fast PC.",
    ),
    "large-v3-turbo": ModelEntry(
        "large-v3-turbo", "Large v3 Turbo", 1620, "multi", False,
        "Moderate", "Best", "The best choice for Tamil and Hindi if you have an NVIDIA card.",
    ),
}

# Verified mapping from faster_whisper.utils._MODELS
_REPO_MAP: dict[str, str] = {
    "distil-small.en": "Systran/faster-distil-whisper-small.en",
    "distil-medium.en": "Systran/faster-distil-whisper-medium.en",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    PARAKEET_ID: "csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8",
}
# Pinned so an upstream re-upload can never change what users run.
_PARAKEET_REVISION = "1ab9323565ddb038682214b292f588070a538ce2"
_PARAKEET_FILES = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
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


def is_parakeet(model_id: str) -> bool:
    return model_id == PARAKEET_ID


def _is_complete_snapshot(snap: Path, model_id: str = "") -> bool:
    """True when a snapshot has every file its engine needs to load it."""
    try:
        if is_parakeet(model_id):
            return all(
                (snap / name).is_file() and (snap / name).stat().st_size > 0
                for name in _PARAKEET_FILES
            )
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


def snapshot_dir(model_id: str) -> Path | None:
    """Folder holding a complete download of `model_id`, or None."""
    snapshots = model_path(model_id) / "snapshots"
    if not snapshots.is_dir():
        return None
    try:
        for snap in snapshots.iterdir():
            if snap.is_dir() and _is_complete_snapshot(snap, model_id):
                return snap
    except OSError:
        pass
    return None


def is_downloaded(model_id: str) -> bool:
    return snapshot_dir(model_id) is not None


def download(model_id: str) -> None:
    """Fetch model files into the local cache. Never loads the model."""
    root = str(models_dir())
    if is_parakeet(model_id):
        from huggingface_hub import snapshot_download

        snapshot_download(
            _REPO_MAP[model_id],
            revision=_PARAKEET_REVISION,
            allow_patterns=list(_PARAKEET_FILES),
            cache_dir=root,
        )
        return
    from faster_whisper.utils import download_model

    download_model(model_id, cache_dir=root)


__all__ = [
    "ModelEntry",
    "MODEL_CATALOG",
    "list_models",
    "get_model_entry",
    "model_path",
    "is_downloaded",
    "is_parakeet",
    "snapshot_dir",
    "download",
    "PARAKEET_ID",
]
