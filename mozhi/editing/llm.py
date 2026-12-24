"""Optional Ollama-compatible local AI polish.

Loopback-only HTTP client with strict timeouts, host validation, and a circuit
breaker. Never auto-downloads models; never sends data off-device.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from urllib import request
from urllib.parse import urlparse

from .prompts import build_cleanup_prompt


_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def is_loopback_url(url: str) -> bool:
    """Strictly verify the configured endpoint points only to localhost."""
    try:
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https"):
            return False
        return (parsed.hostname or "").lower() in _LOOPBACK_HOSTS
    except Exception:
        return False


@dataclass
class OllamaConfig:
    host: str = "http://127.0.0.1:11434"
    model: str = "llama3.2:1b"
    timeout_s: float = 8.0
    enabled: bool = False
    circuit_breaker_s: float = 60.0
    max_failures: int = 2


class CircuitBreaker:
    def __init__(self, max_failures: int = 2, cooldown_s: float = 60.0) -> None:
        self.max_failures = max_failures
        self.cooldown_s = cooldown_s
        self._failures = 0
        self._disabled_until: float = 0.0

    def allow(self) -> bool:
        return time.monotonic() >= self._disabled_until

    def record_success(self) -> None:
        self._failures = 0
        self._disabled_until = 0.0

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self.max_failures:
            self._disabled_until = time.monotonic() + self.cooldown_s

    def reset(self) -> None:
        self._failures = 0
        self._disabled_until = 0.0


class OllamaEditor:
    def __init__(self, cfg: OllamaConfig | None = None) -> None:
        self.cfg = cfg or OllamaConfig()
        self._breaker = CircuitBreaker(self.cfg.max_failures, self.cfg.circuit_breaker_s)

    def _base_url(self) -> str:
        host = (self.cfg.host or "").strip().rstrip("/")
        if not is_loopback_url(host):
            raise RuntimeError("Ollama host must be loopback-only (127.0.0.1 / localhost)")
        return host

    def list_models(self, timeout_s: float = 2.0) -> list[str]:
        """Query locally installed Ollama models (loopback only)."""
        base = self._base_url()
        req = request.Request(f"{base}/api/tags", method="GET")
        with request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = [str(m.get("name", "")).strip() for m in data.get("models", [])]
        return [m for m in models if m]

    def probe(self, timeout_s: float = 2.0) -> tuple[bool, list[str], str]:
        """Check Ollama reachability regardless of enabled flag (for UI test button)."""
        try:
            models = self.list_models(timeout_s=timeout_s)
            self._breaker.reset()
            return True, models, f"Connected ({len(models)} model{'s' if len(models) != 1 else ''} available)"
        except Exception as exc:  # noqa: BLE001
            return False, [], str(exc)

    def available(self) -> bool:
        if not self.cfg.enabled:
            return False
        if not self._breaker.allow():
            return False
        try:
            base = self._base_url()
            req = request.Request(f"{base}/api/tags", method="GET")
            with request.urlopen(req, timeout=1.5) as resp:
                return resp.status == 200
        except Exception:
            return False

    def edit(self, text: str, *, context: str | None = None, style: str = "natural") -> str:
        if not self.available():
            raise RuntimeError("Ollama not available")
        base = self._base_url()
        prompt = self._build_prompt(text, context, style=style)
        payload = {
            "model": self.cfg.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": 0.1 if style in ("formal", "email", "concise") else 0.0,
                "num_predict": max(int(len(text) * 1.5) + 60, 80),
            },
        }
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(
            f"{base}/api/generate",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        t0 = time.monotonic()
        try:
            with request.urlopen(req, timeout=self.cfg.timeout_s) as resp:
                body = resp.read()
        except Exception as exc:
            self._breaker.record_failure()
            raise RuntimeError(f"Ollama request failed: {exc}") from exc
        self._breaker.record_success()
        elapsed = time.monotonic() - t0
        if elapsed > self.cfg.timeout_s:
            raise RuntimeError("Ollama timeout")
        try:
            obj = json.loads(body.decode("utf-8"))
        except Exception as exc:
            raise RuntimeError("Ollama returned invalid JSON") from exc
        cleaned = str(obj.get("response", "")).strip()
        # Strip wrapping quotes some small models occasionally add.
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
            if not (text.startswith(cleaned[0]) and text.endswith(cleaned[0])):
                cleaned = cleaned[1:-1].strip()
        return cleaned

    def _build_prompt(self, text: str, context: str | None, style: str = "natural") -> str:
        return build_cleanup_prompt(text, style=style, context=context)


__all__ = ["OllamaConfig", "CircuitBreaker", "OllamaEditor", "is_loopback_url"]
