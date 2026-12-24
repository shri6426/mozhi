"""Insertion service: clipboard paste with save/restore + keyboard fallback.

Never logs clipboard/transcript content. Serialises insertions. Falls back to
typing when paste is blocked (elevated windows, secure fields, clipboard locks).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Optional

import win32clipboard
import win32con
import win32gui

from ..platform import win as w32


@dataclass
class FocusToken:
    hwnd: int
    thread_id: int
    pid: int
    elevated: bool
    is_password: bool
    title: str


def capture_focus() -> FocusToken:
    hwnd = int(w32.GetForegroundWindow() or 0)
    thread_id, pid = w32.get_window_thread_pid(hwnd)
    title = ""
    try:
        if hwnd:
            title = win32gui.GetWindowText(hwnd)
    except Exception:
        title = ""
    return FocusToken(
        hwnd=hwnd,
        thread_id=int(thread_id or 0),
        pid=int(pid or 0),
        elevated=w32.is_process_elevated(int(pid or 0)),
        is_password=_is_password_field(hwnd),
        title=title,
    )


def foreground_still(token: FocusToken) -> bool:
    try:
        cur = int(w32.GetForegroundWindow() or 0)
        return cur == token.hwnd
    except Exception:
        return False


def _is_elevated(pid: int) -> bool:
    return w32.is_process_elevated(pid)


def _is_password_field(hwnd: int) -> bool:
    """Heuristic: native edit controls with ES_PASSWORD, or password-like
    class names. Web/Electron password boxes are not detected here."""
    if not hwnd:
        return False
    try:
        cls = win32gui.GetClassName(hwnd) or ""
    except Exception:
        return False
    if cls in ("Edit", "Password", "SysPassword"):
        try:
            style = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
            if style & win32con.ES_PASSWORD:
                return True
        except Exception:
            pass
    return "password" in cls.lower()


def _clipboard_call(fn, retries: int = 10, delay: float = 0.03):
    """Run fn() while holding the clipboard open, retrying on contention."""
    last_exc: Exception | None = None
    for _ in range(retries):
        try:
            win32clipboard.OpenClipboard()
        except Exception as exc:  # another process holds it
            last_exc = exc
            time.sleep(delay)
            continue
        try:
            return fn()
        finally:
            try:
                win32clipboard.CloseClipboard()
            except Exception:
                pass
    raise OSError(f"clipboard busy: {last_exc}")


class Clipboard:
    """Snapshot / restore / set helpers. Contents never logged."""

    @staticmethod
    def set_text(text: str) -> None:
        def _do():
            win32clipboard.EmptyClipboard()
            # CF_UNICODETEXT via Win32: win32clipboard adds the terminating NUL.
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
        _clipboard_call(_do)

    @staticmethod
    def get_text() -> str:
        def _do():
            if not win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                return ""
            return win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
        try:
            return _clipboard_call(_do) or ""
        except Exception:
            return ""

    @staticmethod
    def has_text() -> bool:
        try:
            return bool(win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT))
        except Exception:
            return False


class Inserter:
    def __init__(self, enable_typing_fallback: bool = True,
                 restore_clipboard: bool = True) -> None:
        self.enable_typing_fallback = enable_typing_fallback
        self.restore_clipboard = restore_clipboard
        # Last real target window seen when a dictation began (set by the app).
        self.preferred_hwnd: int = 0
        self._lock = threading.Lock()

    def insert(self, text: str) -> tuple[bool, Optional[str]]:
        if not text:
            return False, "EMPTY_TEXT"
        with self._lock:
            return self._insert_unlocked(text)

    def _insert_unlocked(self, text: str) -> tuple[bool, Optional[str]]:
        token = self._resolve_target()
        if token is None:
            return False, "NO_TARGET"

        # Safety: secure field / elevated target
        if token.is_password:
            return False, "SECURE_FIELD"
        if token.elevated and not w32.is_admin():
            return False, "ELEVATED_TARGET"

        # Snapshot clipboard text (best effort; non-text formats are not kept)
        previous_text = ""
        snapshot_ok = False
        if self.restore_clipboard:
            try:
                snapshot_ok = Clipboard.has_text()
                if snapshot_ok:
                    previous_text = Clipboard.get_text()
            except Exception:
                snapshot_ok = False

        pasted = False
        try:
            Clipboard.set_text(text)
            time.sleep(0.08)
            sent = _send_ctrl_v()
            # Give Electron/Chromium apps enough time to consume CF_UNICODETEXT
            # before we restore the user's previous clipboard.
            time.sleep(0.28)
            # We cannot read the target's text back; a successful SendInput
            # plus unchanged foreground is our best confirmation.
            pasted = bool(sent) and foreground_still(token)
        except Exception:
            pasted = False

        # Restore clipboard whether or not the paste worked (best effort).
        if snapshot_ok and self.restore_clipboard:
            try:
                Clipboard.set_text(previous_text)
            except Exception:
                if not pasted:
                    return False, "CLIPBOARD_RESTORE_FAILED"

        if pasted:
            return True, None

        # Fallback: type the text directly with SendInput Unicode.
        if self.enable_typing_fallback:
            try:
                if foreground_still(token) and _type_text(text):
                    return True, None
            except Exception:
                pass
        return False, "PASTE_FAILED"

    def _resolve_target(self) -> Optional[FocusToken]:
        token = capture_focus()
        # If our own window has focus (Hub button, tray menu, ...), try to hand
        # focus back to the last external target captured when dictation began.
        if token.hwnd and w32.is_own_window(token.hwnd):
            pref = int(self.preferred_hwnd or 0)
            if pref and not w32.is_own_window(pref) and _window_exists(pref):
                try:
                    w32.SetForegroundWindow(pref)
                except Exception:
                    pass
                time.sleep(0.08)
                token = capture_focus()
            if w32.is_own_window(token.hwnd):
                return None
        if not token.hwnd:
            return None
        return token


# ------------------------------------------------------------------ input helpers
def _window_exists(hwnd: int) -> bool:
    try:
        return bool(w32.IsWindow(hwnd))
    except Exception:
        return False


def _send_ctrl_v() -> int:
    """Press Ctrl+V via SendInput. Returns the number of events accepted."""
    scan_ctrl = int(w32.MapVirtualKeyW(w32.VK_CONTROL, 0))
    scan_v = int(w32.MapVirtualKeyW(w32.VK_V, 0))
    inputs = [
        w32.key_input(w32.VK_CONTROL, scan_ctrl, 0),
        w32.key_input(w32.VK_V, scan_v, 0),
        w32.key_input(w32.VK_V, scan_v, w32.KEYEVENTF_KEYUP),
        w32.key_input(w32.VK_CONTROL, scan_ctrl, w32.KEYEVENTF_KEYUP),
    ]
    return w32.send_inputs(inputs)


def _type_text(text: str, chunk_units: int = 32) -> bool:
    """Type text as Unicode key events (layout independent, handles emoji)."""
    raw = text.encode("utf-16-le")
    units = [raw[i] | (raw[i + 1] << 8) for i in range(0, len(raw), 2)]
    if not units:
        return False
    sent_any = False
    for start in range(0, len(units), chunk_units):
        chunk = units[start:start + chunk_units]
        inputs = []
        for u in chunk:
            inputs.append(w32.key_input(0, u, w32.KEYEVENTF_UNICODE))
            inputs.append(w32.key_input(0, u, w32.KEYEVENTF_UNICODE | w32.KEYEVENTF_KEYUP))
        accepted = w32.send_inputs(inputs)
        if accepted:
            sent_any = True
        time.sleep(0.002)
    return sent_any


__all__ = ["Inserter", "FocusToken", "capture_focus", "foreground_still", "Clipboard"]
