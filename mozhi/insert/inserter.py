"""Insertion service: clipboard paste with save/restore + keyboard fallback.

Never logs clipboard/transcript content. Serialises insertions. Falls back to
typing when paste is blocked (elevated windows, secure fields, clipboard locks).

Clipboard safety policy:
  * Empty and plain-text clipboards are snapshotted, replaced only for the
    paste, marked excluded from Windows clipboard history/cloud sync where
    supported, then restored.
  * If something else changes the clipboard during the paste, MOZHI leaves the
    newer content alone instead of overwriting it.
  * Rich or non-text clipboards (images, files, HTML, RTF, ...) are never
    modified: MOZHI types the text directly when fallback typing is enabled.
"""

from __future__ import annotations

import ctypes
import threading
import time
from dataclasses import dataclass
from typing import Iterable, Optional

import win32clipboard
import win32con
import win32gui

from ..platform import win as w32


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
_k32.GlobalAlloc.restype = ctypes.c_void_p
_k32.GlobalLock.argtypes = [ctypes.c_void_p]
_k32.GlobalLock.restype = ctypes.c_void_p
_k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
_k32.GlobalUnlock.restype = ctypes.c_int
_k32.GlobalFree.argtypes = [ctypes.c_void_p]
_k32.GlobalFree.restype = ctypes.c_void_p

# Windows 10/11 registered formats understood by clipboard history and cloud
# clipboard. A zero DWORD (or mere presence for the exclusion format) tells
# those features not to retain the temporary transcript clip.
_PRIVATE_CLIPBOARD_FORMATS = (
    "CanIncludeInClipboardHistory",
    "CanUploadToCloudClipboard",
    "ExcludeClipboardContentFromMonitorProcessing",
)

# Formats Windows exposes for a plain Unicode text clipboard. Keeping this set
# strict means rich/HTML/file/image clipboards take the safe typing path.
_SAFE_TEXT_FORMATS = frozenset({
    int(win32con.CF_UNICODETEXT),
    int(win32con.CF_LOCALE),
    int(win32con.CF_TEXT),
    int(win32con.CF_OEMTEXT),
})


@dataclass
class FocusToken:
    hwnd: int
    thread_id: int
    pid: int
    elevated: bool
    is_password: bool
    title: str


def _is_password_target(hwnd: int, thread_id: int) -> bool:
    """True if the foreground window or its focused child is a native password
    control. Dialogs keep foreground on the top-level window while an Edit child
    carries ES_PASSWORD, so both are inspected."""
    if _is_password_field(hwnd):
        return True
    try:
        focus_hwnd = int(w32.get_focus_hwnd(thread_id) or 0)
    except Exception:
        focus_hwnd = 0
    if focus_hwnd and focus_hwnd != hwnd:
        return _is_password_field(focus_hwnd)
    return False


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
        is_password=_is_password_target(hwnd, int(thread_id or 0)),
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


def _is_safe_text_formats(formats: Iterable[int]) -> bool:
    """True when the clipboard is empty or holds only restorable plain text."""
    fmts = set(formats)
    if not fmts:
        return True
    return fmts.issubset(_SAFE_TEXT_FORMATS) and win32con.CF_UNICODETEXT in fmts


def _mark_private_clipboard() -> None:
    """Exclude the current clipboard clip from history/cloud sync (best effort).

    Must be called while the clipboard is open. Unsupported Windows versions
    simply ignore these registered formats.
    """
    for name in _PRIVATE_CLIPBOARD_FORMATS:
        try:
            fmt = win32clipboard.RegisterClipboardFormat(name)
            handle = _k32.GlobalAlloc(0x0002, 4)  # GMEM_MOVEABLE
            if not handle:
                continue
            ptr = _k32.GlobalLock(handle)
            if not ptr:
                _k32.GlobalFree(handle)
                continue
            ctypes.memset(ptr, 0, 4)
            _k32.GlobalUnlock(handle)
            try:
                win32clipboard.SetClipboardData(fmt, handle)
            except Exception:
                _k32.GlobalFree(handle)
        except Exception:
            continue


class Clipboard:
    """Snapshot / restore / set helpers. Contents never logged."""

    @staticmethod
    def set_text(text: str, private: bool = False) -> int:
        """Set CF_UNICODETEXT and return the clipboard sequence number.

        When ``private`` is true the clip is also marked as excluded from
        Windows clipboard history and cloud clipboard sync where supported.
        """
        def _do():
            win32clipboard.EmptyClipboard()
            # CF_UNICODETEXT via Win32: win32clipboard adds the terminating NUL.
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
            if private:
                _mark_private_clipboard()
            try:
                return int(win32clipboard.GetClipboardSequenceNumber())
            except Exception:
                return 0
        return int(_clipboard_call(_do) or 0)

    @staticmethod
    def clear() -> None:
        def _do():
            win32clipboard.EmptyClipboard()
        _clipboard_call(_do)

    @staticmethod
    def sequence_number() -> int:
        try:
            return int(win32clipboard.GetClipboardSequenceNumber())
        except Exception:
            return 0

    @staticmethod
    def snapshot_text_only() -> tuple[bool, str]:
        """Return ``(safe_to_restore, previous_text)``.

        ``safe_to_restore`` is false for rich/non-text clipboards so callers can
        avoid destroying images, files, HTML, RTF, or multiple formats.
        """
        def _do():
            formats: list[int] = []
            fmt = 0
            while True:
                fmt = int(win32clipboard.EnumClipboardFormats(fmt) or 0)
                if not fmt:
                    break
                formats.append(fmt)
            if not _is_safe_text_formats(formats):
                return False, ""
            if win32con.CF_UNICODETEXT not in formats:
                return True, ""
            return True, win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT) or ""
        try:
            return _clipboard_call(_do)
        except Exception:
            return False, ""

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

        # Snapshot only when the clipboard is empty or plain text. Rich and
        # non-text clipboards are left completely untouched (typed instead).
        previous_text = ""
        if self.restore_clipboard:
            safe_text, previous_text = Clipboard.snapshot_text_only()
            if not safe_text:
                if not self.enable_typing_fallback:
                    return False, "CLIPBOARD_UNSAFE"
                return self._type_fallback(token, text)

        pasted = False
        temp_set = False
        temp_seq = 0
        try:
            # Temporary paste clips are ALWAYS marked excluded from Windows
            # clipboard history/cloud sync. Restoring the previous clipboard is
            # a separate user preference; disabling restore must not leave the
            # dictated transcript in clipboard history.
            temp_seq = Clipboard.set_text(text, private=True)
            temp_set = True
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
            if self.restore_clipboard and not temp_set:
                # set_text failed; best-effort put the snapshot back in case it
                # failed after emptying the clipboard.
                try:
                    if previous_text:
                        Clipboard.set_text(previous_text)
                    else:
                        Clipboard.clear()
                except Exception:
                    pass

        # Restore clipboard only if it still holds our temporary clip. If the
        # user or another app changed it during paste, their newer content wins.
        if self.restore_clipboard and temp_set:
            try:
                cur_seq = Clipboard.sequence_number()
                unchanged = (cur_seq == temp_seq) if temp_seq else True
                if unchanged:
                    if previous_text:
                        Clipboard.set_text(previous_text)
                    else:
                        Clipboard.clear()
            except Exception:
                if not pasted:
                    return False, "CLIPBOARD_RESTORE_FAILED"

        if pasted:
            return True, None

        # Fallback: type the text directly with SendInput Unicode.
        if self.enable_typing_fallback:
            return self._type_fallback(token, text)
        return False, "PASTE_FAILED"

    def _type_fallback(self, token: FocusToken, text: str) -> tuple[bool, Optional[str]]:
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
