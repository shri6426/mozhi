"""Transcribe while the user is still talking.

Without this, all the work starts when the shortcut is released, so a
one-minute dictation makes you wait for one minute's worth of audio. Here a
background thread watches the recording and transcribes finished phrases at
natural pauses. On release only the last phrase is left.

Two moves, both made only at a real pause (Silero VAD):

* commit  - enough speech is pending: transcribe it and never look at it again.
* preview - little speech is pending: transcribe it speculatively. If the user
            releases without saying more, the answer is already there.

The recording itself is never consumed. If anything here fails, `finish()`
raises and the orchestrator transcribes the whole clip the ordinary way.
"""

from __future__ import annotations

import re
import threading
from typing import Callable

import numpy as np

SR = 16000
POLL_S = 0.12
PAUSE_S = 0.50          # silence that counts as the end of a phrase
PAUSE_LONG_S = 0.26     # accepted once OVERDUE_S of speech is waiting
OVERDUE_S = 10.0
COMMIT_MIN_S = 7.0      # shorter chunks cost accuracy (too little context)
MIN_NEW_S = 0.6
_VAD_WINDOW_S = 1.4
_SPEECH = 0.45
_SILENCE = 0.30
_FRAME = 512
_CONTINUES = re.compile(r"^[a-z]")
# Words that are only capitalised because an engine thought a sentence began.
_FALSE_CAPITAL = re.compile(
    r"^(?:A|An|The|And|But|Or|So|To|Of|In|On|At|For|With|That|This|It|Is|If|"
    r"As|By|From|They|We|You|He|She|When|Then|Because|Which|Who)\b"
)


def speech_probs(samples: np.ndarray) -> np.ndarray:
    """Per-32 ms speech probability from faster-whisper's bundled Silero VAD."""
    from faster_whisper.vad import get_vad_model

    if samples.size == 0:
        return np.zeros(0, dtype=np.float32)
    padded = np.pad(samples, (0, -samples.size % _FRAME))
    return np.asarray(get_vad_model()(padded)).reshape(-1)


def _to_float(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def _leveled(samples: np.ndarray) -> np.ndarray:
    """Lift quiet microphones so the VAD threshold means the same everywhere."""
    if samples.size == 0:
        return samples
    rms = float(np.sqrt(np.mean(samples * samples)))
    if rms <= 0.0015 or rms >= 0.08:
        return samples
    return np.clip(samples * min(0.08 / rms, 10.0), -1.0, 1.0)


def join_phrases(parts: list[str]) -> str:
    """Join chunk texts, undoing the full stop engines add at a mid-sentence cut."""
    out = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if out and _CONTINUES.match(part):
            out = re.sub(r"(?:\.{3}|\u2026|\.)$", "", out)
        elif out and re.search(r"(?:\.{3}|\u2026|[^.!?\u2026:\"')\]])$", out):
            # The last phrase trailed off, so this one carries straight on.
            out = re.sub(r"(?:\.{3}|\u2026)$", "", out)
            if _FALSE_CAPITAL.match(part):
                part = part[0].lower() + part[1:]
        out = f"{out} {part}" if out else part
    return out


class LiveSession:
    """One recording's worth of incremental transcription."""

    def __init__(
        self,
        capture,
        transcribe: Callable[..., tuple[str, dict]],
        *,
        language: str | None = None,
        initial_prompt: str | None = None,
        on_text: Callable[[str], None] | None = None,
    ) -> None:
        self._capture = capture
        self._transcribe = transcribe
        self._language = language
        self._prompt = initial_prompt
        self._on_text = on_text
        self._stop = threading.Event()
        self._cancelled = False
        self._error: Exception | None = None
        self._parts: list[str] = []
        self._metas: list[dict] = []
        self._committed = 0                             # absolute capture-rate sample
        self._preview: tuple[int, str, dict] | None = None   # (end, text, meta)
        self._thread = threading.Thread(target=self._run, name="mozhi-live", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def cancel(self) -> None:
        self._cancelled = True
        self._stop.set()

    # ------------------------------------------------------------ worker
    def _run(self) -> None:
        try:
            while not self._stop.wait(POLL_S):
                self._step()
        except Exception as exc:  # noqa: BLE001 - finish() falls back
            self._error = exc

    def _call(self, pcm: bytes) -> tuple[str, dict]:
        text, meta = self._transcribe(
            pcm, language=self._language, initial_prompt=self._prompt
        )
        # Short later phrases are easy to mis-detect; once the language is
        # clear, keep it for the rest of this recording.
        if (
            self._language is None and text
            and float(meta.get("language_probability") or 0.0) >= 0.7
        ):
            self._language = meta.get("language")
        return text, meta

    def _step(self) -> None:
        rate = self._capture.capture_rate
        # Cheap check first: only the last moment, to see if a pause is on.
        end_now = self._capture.read_from(1 << 62)[1]
        if (end_now - self._committed) < MIN_NEW_S * rate:
            return
        if self._preview and (end_now - self._preview[0]) < 0.3 * rate:
            return
        window_start = max(self._committed, end_now - int(_VAD_WINDOW_S * rate))
        tail_pcm, end = self._capture.read_from(window_start)
        probs = speech_probs(_leveled(_to_float(tail_pcm)))
        overdue = (end_now - self._committed) > OVERDUE_S * rate
        quiet = int((PAUSE_LONG_S if overdue else PAUSE_S) * SR / _FRAME)
        if probs.size < quiet or float(probs[-quiet:].max()) >= _SILENCE:
            return
        if self._preview and not (probs >= _SPEECH).any():
            return                                      # still the same pause

        pcm, end = self._capture.read_from(self._committed)
        samples = _leveled(_to_float(pcm))
        speech = speech_probs(samples) >= _SPEECH
        if not speech.any():
            return
        if self._preview:
            # Same pause as the last preview, just more silence after it.
            seen = int((self._preview[0] - self._committed) * SR / rate) // _FRAME
            if not speech[seen:].any():
                return

        text, meta = self._call(pcm)
        if self._cancelled:
            return
        if samples.size / SR >= COMMIT_MIN_S:
            # Keep a sliver of the pause so the next phrase's onset is intact.
            self._committed = end - int(0.1 * rate)
            self._parts.append(text)
            self._metas.append(meta)
            self._preview = None
            self._announce("")
        else:
            self._preview = (end, text, meta)
            self._announce(text)

    def _announce(self, tentative: str) -> None:
        if self._on_text is not None and not self._cancelled:
            try:
                self._on_text(join_phrases([*self._parts, tentative]))
            except Exception:
                pass

    # ------------------------------------------------------------ release
    def finish(self, pcm: bytes, should_stop: Callable[[], bool] = lambda: False) -> tuple[str, dict]:
        """Combine committed phrases with whatever came after them.

        `pcm` is the complete recording returned by capture.stop().
        """
        self._stop.set()
        self._thread.join(timeout=30.0)
        if self._thread.is_alive():
            raise RuntimeError("live transcription did not stop")
        if self._error is not None:
            raise self._error
        if should_stop():
            return "", {}

        rate = self._capture.capture_rate
        total = self._capture.last_total

        def after(position: int) -> bytes:
            n = max(0, int(round((total - position) * SR / rate))) * 2
            return pcm[-n:] if n else b""

        parts, metas = list(self._parts), list(self._metas)
        reused = False
        if self._preview is not None:
            end, text, meta = self._preview
            probs = speech_probs(_leveled(_to_float(after(end))))
            # One stray frame is a key click, two in a row is a word.
            speaking = probs >= _SPEECH
            if not (speaking[1:] & speaking[:-1]).any():
                parts.append(text)
                metas.append(meta)
                reused = True
        if not reused:
            tail = after(self._committed)
            if len(tail) >= int(0.1 * SR) * 2:
                text, meta = self._call(tail)
                parts.append(text)
                metas.append(meta)
        merged = dict(metas[-1]) if metas else {}
        merged["engine_ms"] = sum(int(m.get("engine_ms") or 0) for m in metas)
        merged["live_chunks"] = len(self._parts)
        merged["preview_used"] = reused
        return join_phrases(parts), merged


__all__ = ["LiveSession", "join_phrases", "speech_probs"]
