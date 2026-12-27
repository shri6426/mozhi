"""Session state machine for a dictation turn.

States:
    Idle -> Arming -> Recording -> Finalizing -> Transcribing -> Editing -> Inserting -> Idle
    Recording -> Cancelled: short tap guard, Esc, or desktop lock
    Finalizing -> Error: microphone lost (MIC_LOST)
    Transcribing -> Error: ASR failure (ASR_ERROR)
    Transcribing -> NoSpeech -> Idle: empty transcript
    Editing -> Inserting: deterministic rules/styles (falls back to raw on error)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional


class SessionState(Enum):
    IDLE = auto()
    ARMING = auto()
    RECORDING = auto()
    CANCELLED = auto()
    FINALIZING = auto()
    TRANSCRIBING = auto()
    EDITING = auto()
    INSERTING = auto()
    NOSPEECH = auto()
    ERROR = auto()


@dataclass
class Session:
    state: SessionState = SessionState.IDLE
    raw_text: str = ""
    final_text: str = ""
    started_at: float = 0.0
    release_at: float = 0.0
    inserted_at: Optional[float] = None
    audio_duration_s: float = 0.0
    error: Optional[str] = None
    method: str = "raw"  # raw | rules | rules_fallback
    warnings: list[str] = field(default_factory=list)

    def transition(self, new: SessionState) -> None:
        self.state = new

    def latency_ms(self) -> float | None:
        if self.release_at and self.inserted_at:
            return (self.inserted_at - self.release_at) * 1000.0
        return None


__all__ = ["SessionState", "Session"]
