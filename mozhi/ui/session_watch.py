"""Publish Windows session-lock / shutdown events onto MOZHI's event bus.

The orchestrator listens for ``session_desktop_lock`` so a dictation in flight
can be cancelled instead of being pasted into whatever is focused after the
user returns to their desk. This module is the production publisher: it
registers the Hub window for WTS session notifications and observes its native
window messages through Qt's native event filter.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject
from PySide6.QtWidgets import QApplication

from ..core.bus import Event
from ..platform import win as w32


def lock_event_source(msg) -> str | None:
    """Return the lock-event source for a Win32 MSG, or None if unrelated."""
    try:
        if (
            msg.message == w32.WM_WTSSESSION_CHANGE
            and int(msg.wParam) == w32.WTS_SESSION_LOCK
        ):
            return "wts_lock"
        if msg.message == w32.WM_ENDSESSION and int(msg.wParam):
            return "session_end"
    except Exception:
        pass
    return None


class SessionLockWatcher(QObject, QAbstractNativeEventFilter):
    """Observe WM_WTSSESSION_CHANGE / WM_ENDSESSION for one top-level window."""

    def __init__(self, bus, window, parent=None) -> None:
        QObject.__init__(self, parent)
        QAbstractNativeEventFilter.__init__(self)
        self.bus = bus
        self._hwnd = 0
        self._registered = False
        self._app = QApplication.instance()
        try:
            self._hwnd = int(window.winId())
        except Exception:
            self._hwnd = 0
        if self._app is not None:
            try:
                self._app.installNativeEventFilter(self)
            except Exception:
                pass
        if self._hwnd:
            try:
                self._registered = bool(
                    w32.WTSRegisterSessionNotification(
                        self._hwnd, w32.NOTIFY_FOR_THIS_SESSION
                    )
                )
            except Exception:
                self._registered = False

    def handle_message(self, msg) -> bool:
        """Publish a desktop-lock event for lock/shutdown window messages.

        Returns True when the message was recognised as a lock/shutdown signal.
        Kept separate from the Qt filter so it can be unit-tested with a plain
        MSG structure.
        """
        source = lock_event_source(msg)
        if source is None:
            return False
        try:
            self.bus.publish(Event("session_desktop_lock", {"source": source}))
        except Exception:
            pass
        return True

    def nativeEventFilter(self, event_type, message):
        try:
            etype = bytes(event_type)
        except Exception:
            etype = b""
        if etype in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                addr = int(message)
                if addr:
                    msg = ctypes.cast(addr, ctypes.POINTER(wintypes.MSG)).contents
                    self.handle_message(msg)
            except Exception:
                pass
        return False, 0

    def stop(self) -> None:
        if self._app is not None:
            try:
                self._app.removeNativeEventFilter(self)
            except Exception:
                pass
            self._app = None
        if self._hwnd and self._registered:
            try:
                w32.WTSUnRegisterSessionNotification(self._hwnd)
            except Exception:
                pass
        self._registered = False
        self._hwnd = 0


__all__ = ["SessionLockWatcher", "lock_event_source"]
