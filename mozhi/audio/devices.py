"""Audio device enumeration helpers.

Windows lists every physical microphone several times (once per PortAudio host
API: MME, DirectSound, WASAPI, WDM-KS). WDM-KS devices are exclusive-mode and
generally reject 16 kHz; the same microphone appears under the other APIs. We
return one entry per microphone, preferring MME (which resamples transparently)
and falling back to DirectSound/WASAPI. AudioCapture also resamples when a
device only opens at its native rate (e.g. 48 kHz WASAPI).
"""

from __future__ import annotations

import sounddevice as sd

_HOSTAPI_PREFERENCE = ("MME", "Windows DirectSound", "Windows WASAPI")


def _hostapi_name(index: int) -> str:
    try:
        return str(sd.query_hostapis(index).get("name", ""))
    except Exception:
        return ""


def _hostapi_rank(name: str) -> int:
    try:
        return _HOSTAPI_PREFERENCE.index(name)
    except ValueError:
        return len(_HOSTAPI_PREFERENCE)


def _is_mapper(name: str) -> bool:
    return name.startswith("Microsoft Sound Mapper") or name.startswith("Primary Sound")


def input_devices() -> list[dict]:
    """Selectable microphones, most compatible first.

    Each item: {"index": int, "name": str, "hostapi": str, "is_default": bool}.
    Duplicate names (same mic exposed by several host APIs) are collapsed to
    the best-ranked one; generic mapper entries are dropped when a real device
    exists.
    """
    try:
        default_idx = default_input_device()
    except Exception:
        default_idx = None
    entries: list[dict] = []
    try:
        devices = sd.query_devices()
    except Exception:
        return []
    for i, d in enumerate(devices):
        try:
            if int(d.get("max_input_channels", 0) or 0) <= 0:
                continue
        except Exception:
            continue
        api = _hostapi_name(int(d.get("hostapi", -1)))
        if "WDM-KS" in api:
            continue
        entries.append({
            "index": i,
            "name": str(d.get("name", i)),
            "hostapi": api,
            "is_default": (i == default_idx),
        })
    real = [e for e in entries if not _is_mapper(e["name"])]
    if real:
        entries = real
    # One entry per microphone name: keep the best host API (MME first).
    entries.sort(key=lambda e: (_hostapi_rank(e["hostapi"]), not e["is_default"], e["index"]))
    unique: list[dict] = []
    for e in entries:
        key = e["name"].strip().lower()
        dup = False
        for kept in unique:
            k = kept["name"].strip().lower()
            if k == key:
                dup = True
                break
            # PortAudio's MME backend truncates device names to 31 chars, so
            # "Microphone Array (Realtek(R) Au" and "Microphone Array
            # (Realtek(R) Audio)" are the same microphone.
            if (len(k) == 31 and key.startswith(k)) or (len(key) == 31 and k.startswith(key)):
                dup = True
                break
        if not dup:
            unique.append(e)
    # Default device first so combo boxes open on the right choice.
    unique.sort(key=lambda e: (not e["is_default"], _hostapi_rank(e["hostapi"])))
    return unique


def default_input_device() -> int | None:
    try:
        d = sd.query_devices(kind="input")
        idx = int(d.get("index", -1))
        return idx if idx >= 0 else None
    except Exception:
        return None


__all__ = ["input_devices", "default_input_device"]
