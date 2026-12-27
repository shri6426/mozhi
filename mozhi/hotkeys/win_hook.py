"""Global chord handling via WH_KEYBOARD_LL on a dedicated thread.

Detects key down/up from actual key events (not GetAsyncKeyState), ignores
injected events to avoid feedback loops, coalesces auto-repeat. Emits bus
events: ptt_down, ptt_up, ptt_tap, handsfree_toggle, esc.

Important: the hook callback runs on the hook thread and Windows silently
removes low-level hooks whose callback takes too long (LowLevelHooksTimeout).
The callback therefore only updates chord state and publishes events; the
orchestrator queues work on its own worker thread. Nothing here may block.
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from typing import Iterable

from ..platform import win as w32
from ..core.bus import EventBus, Event


# Default chord definitions (Win + Shift push-to-talk, Win + Shift + Space hands-free)
PUSH_TO_TALK = {w32.VK_WIN, w32.VK_SHIFT}               # Win + Shift (hold)
HANDS_FREE = {w32.VK_WIN, w32.VK_SHIFT, w32.VK_SPACE}   # Win + Shift + Space (toggle)
CANCEL = {w32.VK_ESCAPE}

# Model keys are not part of the chord. When a modifier key is pressed by
# itself we must not treat it as a chord press.
_CHORD_MODIFIERS = {w32.VK_CONTROL, w32.VK_WIN, w32.VK_SPACE, w32.VK_ESCAPE}

# WH_KEYBOARD_LL gives left/right-specific codes for modifiers (e.g. left Ctrl
# is 0xA2, never 0x11). Normalize them so one chord matches either side.
_VK_NORMALIZE = {
    w32.VK_LCONTROL: w32.VK_CONTROL, w32.VK_RCONTROL: w32.VK_CONTROL,
    w32.VK_LMENU: w32.VK_MENU, w32.VK_RMENU: w32.VK_MENU,
    w32.VK_LSHIFT: w32.VK_SHIFT, w32.VK_RSHIFT: w32.VK_SHIFT,
    w32.VK_RWIN: w32.VK_WIN,
}


_ALLOW_INJECTED = os.environ.get("MOZHI_ALLOW_INJECTED") == "1"


def _normalize_vk(vk: int) -> int:
    return _VK_NORMALIZE.get(vk, vk)


def _vk_name(vk: int) -> str:
    table = {
        w32.VK_CONTROL: "Ctrl", w32.VK_WIN: "Win", w32.VK_SPACE: "Space",
        w32.VK_ESCAPE: "Esc", w32.VK_SHIFT: "Shift", w32.VK_MENU: "Alt",
    }
    return table.get(vk, str(vk))


class HotkeyService:
    def __init__(self, bus: EventBus,
                 ptt_chord: Iterable[int] = PUSH_TO_TALK,
                 handsfree_chord: Iterable[int] = HANDS_FREE,
                 cancel_chord: Iterable[int] = CANCEL,
                 tap_guard_ms: int = 250,
                 hf_cancel_window_ms: int = 450,
                 debug: bool = False) -> None:
        self.bus = bus
        self.ptt_chord = set(ptt_chord)
        self.handsfree_chord = set(handsfree_chord)
        self.cancel_chord = set(cancel_chord)
        self.tap_guard_ms = tap_guard_ms
        self.hf_cancel_window_ms = hf_cancel_window_ms
        self.debug = debug
        self._pressed: set[int] = set()
        self._hook: int | None = None
        self._proc = None              # keep the ctypes callback alive
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._ptt_down_time: float = 0.0
        self._ptt_active = False       # a push-to-talk hold is in progress
        self._hf_active = False        # hands-free mode is currently on
        # True between emitting a start press and the pipeline confirming it
        # with "recording"/"error". Protects a new press made while the
        # previous dictation is still finishing from being cleared by that
        # previous dictation's trailing "idle" status.
        self._awaiting_record = False
        # monotonic time hands-free was switched on (used for the quick
        # double-tap cancel window, measured at the keyboard).
        self._hf_arm_time = 0.0
        self._lock = threading.RLock()
        self._last_emit: dict[str, float] = {}

    def set_chords(self, ptt_chord: Iterable[int], handsfree_chord: Iterable[int]) -> bool:
        """Update active shortcuts live without restarting the hook thread.

        Refuses (returns False) while a hold / hands-free session is active or a
        start press is still queued. Resetting chord state mid-session would make
        the hook ignore the eventual key-up and leave the microphone recording.
        Callers should retry once the session is idle.
        """
        with self._lock:
            if self._ptt_active or self._hf_active or self._awaiting_record:
                return False
            self.ptt_chord = set(ptt_chord)
            self.handsfree_chord = set(handsfree_chord)
            self._ptt_down_time = 0.0
            self._hf_arm_time = 0.0
            return True

    # ------------------------------------------------------------------ start/stop
    def start(self) -> None:
        self._stop.clear()
        self._awaiting_record = False
        self._thread = threading.Thread(target=self._run, name="mozhi-hotkey", daemon=True)
        self._thread.start()
        # Keep hands-free / hold state in sync if the session ends some other way
        # (Esc cancel, insertion error, desktop lock, ...).
        self.bus.subscribe("status", self._on_status)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.ident:
            try:
                w32.PostThreadMessage(self._thread.ident, w32.WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self._hook = None
        self._proc = None

    def _on_status(self, event: Event) -> None:
        payload = event.payload
        if payload in ("recording", "error"):
            # The pipeline accepted (or failed) the press we were waiting for.
            with self._lock:
                self._awaiting_record = False
            return
        if payload != "idle":
            return
        with self._lock:
            if self._awaiting_record:
                # This "idle" is the tail of the previous dictation; our queued
                # ptt_down / handsfree start is processed right after it. Do
                # not wipe the new press's chord state.
                return
            # Session finished for any reason: clear chord state so the next
            # press starts cleanly.
            self._hf_active = False
            self._ptt_active = False
            self._ptt_down_time = 0.0
            self._hf_arm_time = 0.0

    def _emit(self, kind: str, payload: dict | None = None) -> None:
        try:
            self.bus.publish(Event(kind, payload or {}))
        except Exception:
            pass

    # ------------------------------------------------------------------ hook thread
    def _run(self) -> None:
        # A bound method wrapped in HOOKPROC gets (self, nCode, wParam, lParam).
        # Never wrap an unbound method with @WINFUNCTYPE: the C prototype then
        # supplies only 3 arguments and `self` swallows nCode ("missing lParam").
        self._proc = w32.HOOKPROC(self._callback)
        self._hook = w32.SetWindowsHookEx(w32.WH_KEYBOARD_LL, self._proc, None, 0)
        if not self._hook:
            print("[mozhi] Could not install the keyboard hook (SetWindowsHookEx failed).",
                  file=sys.stderr, flush=True)
            self._emit("error", {"code": "HOTKEY_FAILED",
                                 "message": "Could not install keyboard hook"})
            return
        with self._lock:
            self._pressed.clear()
        msg = w32.MSG()
        while not self._stop.is_set():
            ret = w32.GetMessage(ctypes.byref(msg), None, 0, 0)
            if ret > 0:
                w32.TranslateMessage(ctypes.byref(msg))
                w32.DispatchMessage(ctypes.byref(msg))
            else:
                break
        if self._hook:
            try:
                w32.UnhookWindowsHookEx(self._hook)
            except Exception:
                pass
            self._hook = None

    def _callback(self, nCode: int, wParam: int, lParam) -> int:
        try:
            if nCode >= 0 and lParam:
                hook = lParam.contents
                raw_vk = int(hook.vkCode)
                vk = _normalize_vk(raw_vk)
                flags = int(hook.flags)
                if self.debug:
                    print(
                        f"[hk] rawvk={raw_vk:#x} vk={vk:#x} flags={flags:#x} "
                        f"extra={int(hook.dwExtraInfo):#x}",
                        flush=True,
                    )
                # Ignore only MOZHI's OWN injected keys (clipboard paste,
                # Unicode typing), recognised by our dwExtraInfo tag. Injected
                # input from Remote Desktop, On-Screen Keyboard, PowerToys
                # Keyboard Manager or OEM remappers is real user input and must
                # still work. Do NOT confuse LLKHF_INJECTED (0x10) with
                # LLKHF_EXTENDED (0x01): the Windows key itself is extended.
                injected = flags & (w32.LLKHF_INJECTED | w32.LLKHF_LOWER_IL_INJECTED)
                own_injected = bool(injected) and int(hook.dwExtraInfo) == w32.MOZHI_INJECT_TAG
                # MOZHI_ALLOW_INJECTED=1 is a test-only switch so automated
                # end-to-end tests can drive this exact hook with SendInput.
                if not own_injected or _ALLOW_INJECTED:
                    is_up = bool(flags & w32.LLKHF_UP)
                    self._handle_key(vk, is_up, raw_vk)
        except Exception as exc:  # noqa: BLE001
            # Never let a Python exception escape into the Win32 hook chain.
            try:
                print(f"[mozhi] hotkey callback error: {type(exc).__name__}: {exc}",
                      file=sys.stderr, flush=True)
            except Exception:
                pass
        try:
            # lParam arrives as LP_KBDLLHOOKSTRUCT; CallNextHookEx wants an
            # integer LPARAM. Passing the pointer object raises ArgumentError
            # (which used to be swallowed, skipping the rest of the chain).
            if isinstance(lParam, int):
                lp = lParam
            else:
                lp = ctypes.cast(lParam, ctypes.c_void_p).value or 0
            return w32.CallNextHookEx(self._hook or 0, nCode, wParam, lp)
        except Exception:
            return 0

    # ------------------------------------------------------------------ chord logic
    def _handle_key(self, vk: int, is_up: bool, raw_vk: int | None = None) -> None:
        with self._lock:
            if not is_up:
                if vk in self._pressed:
                    # Coalesce auto-repeat — unless the earlier key-up was lost
                    # (UAC / secure desktop, session switch, hook timeout) and the
                    # key is no longer physically down; otherwise the chord
                    # would stay dead until restart. Query the PHYSICAL key
                    # code (raw_vk) so right-Win/right-Ctrl are checked
                    # separately from their left-hand counterparts.
                    try:
                        really_down = bool(w32.GetAsyncKeyState(raw_vk or vk) & 0x8000)
                    except Exception:
                        really_down = True
                    if really_down:
                        return
                    self._pressed.discard(vk)
                self._pressed.add(vk)
                self._on_key_down(vk)
            else:
                self._pressed.discard(vk)
                self._on_key_up(vk)

    def _on_key_down(self, vk: int) -> None:
        now = time.monotonic()
        pressed = self._pressed

        # Cancel: Esc alone while a session is live. The orchestrator ignores
        # it when idle.
        if vk == w32.VK_ESCAPE and self.cancel_chord <= pressed:
            self._emit("esc")

        # Hands-free toggle: Ctrl+Win+Space. First press switches hands-free
        # on (also upgrades an in-progress PTT hold); next press switches it off.
        if self.handsfree_chord <= pressed:
            if not self._hf_active:
                self._hf_active = True
                self._ptt_active = False
                self._ptt_down_time = 0.0
                self._hf_arm_time = now
                self._awaiting_record = True
                if self.debug:
                    print("[mozhi] handsfree ON", flush=True)
                self._emit("handsfree_toggle", {"start": True})
            else:
                # The chord became complete while hands-free was already on:
                # a fresh press (auto-repeat is coalesced above), so toggle off
                # whichever of Ctrl/Win/Space was pressed last. Merely holding
                # the previous chord does not re-enter this branch.
                quick = False
                if self._hf_arm_time:
                    quick = (now - self._hf_arm_time) * 1000.0 < self.hf_cancel_window_ms
                self._hf_active = False
                self._awaiting_record = False
                self._hf_arm_time = 0.0
                if self.debug:
                    print("[mozhi] handsfree OFF", flush=True)
                self._emit("handsfree_toggle", {"start": False, "quick": quick})
            return

        # Push-to-talk: Ctrl+Win held (without Space). Fire once when the chord
        # becomes complete.
        if self.ptt_chord <= pressed and not self._hf_active and not self._ptt_active:
            self._ptt_active = True
            self._ptt_down_time = now
            self._awaiting_record = True
            if self.debug:
                print("[mozhi] ptt DOWN", flush=True)
            self._emit("ptt_down", {})

    def _on_key_up(self, vk: int) -> None:
        now = time.monotonic()

        # Hands-free: releasing keys does nothing; only the chord toggles.
        if self._hf_active:
            return

        # Push-to-talk: releasing ANY chord key ends the hold.
        if self._ptt_active and vk in self.ptt_chord:
            held_ms = (now - self._ptt_down_time) * 1000.0 if self._ptt_down_time else 0.0
            self._ptt_active = False
            self._ptt_down_time = 0.0
            self._awaiting_record = False
            if held_ms < self.tap_guard_ms:
                if self.debug:
                    print(f"[mozhi] ptt TAP {held_ms:.0f}ms", flush=True)
                self._emit("ptt_tap", {})
            else:
                if self.debug:
                    print(f"[mozhi] ptt UP {held_ms:.0f}ms", flush=True)
                self._emit("ptt_up", {})
