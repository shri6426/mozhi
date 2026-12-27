"""Windows-specific helpers: DPI awareness, single instance, hotkey constants."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
ole32 = ctypes.windll.ole32

# Virtual-key codes
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_SHIFT = 0x10
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_WIN = 0x5B  # generic alias used by the chord definitions
# Low-level keyboard hooks report physical left/right modifier keys with
# these codes instead of the generic VK_CONTROL / VK_MENU / VK_SHIFT.
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_SPACE = 0x20
VK_ESCAPE = 0x1B
VK_VOLUME_MUTE = 0xAD

# Low-level hook flags (KBDLLHOOKSTRUCT.flags, from winuser.h):
#   KF_EXTENDED >> 8 = 0x01, LLKHF_LOWER_IL_INJECTED = 0x02,
#   LLKHF_INJECTED = 0x10, KF_ALTDOWN >> 8 = 0x20, KF_UP >> 8 = 0x80.
# NOTE: the Windows key (VK_LWIN/VK_RWIN), right Ctrl/Alt and the navigation
# keys are "extended" and set 0x01 on real hardware. Never use 0x01 as the
# injected test or those keys get dropped.
LLKHF_EXTENDED = 0x00000001
LLKHF_LOWER_IL_INJECTED = 0x00000002
LLKHF_INJECTED = 0x00000010
LLKHF_ALTDOWN = 0x00000020
LLKHF_UP = 0x00000080
WH_KEYBOARD_LL = 13

# Window messages
WM_HOTKEY = 0x0312
WM_ENDSESSION = 0x0016
WM_QUERYENDSESSION = 0x0011
WM_CLOSE = 0x0010
WM_QUIT = 0x0012

MSG = wintypes.MSG

PostThreadMessage = user32.PostThreadMessageW
PostThreadMessage.restype = wintypes.BOOL
PostThreadMessage.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

# Thread/desktop switch notifications
WM_WTSSESSION_CHANGE = 0x02B1
WTS_SESSION_LOCK = 0x7
WTS_SESSION_UNLOCK = 0x8
NOTIFY_FOR_THIS_SESSION = 0

wtsapi32 = ctypes.windll.wtsapi32
WTSRegisterSessionNotification = wtsapi32.WTSRegisterSessionNotification
WTSRegisterSessionNotification.restype = wintypes.BOOL
WTSRegisterSessionNotification.argtypes = [wintypes.HWND, wintypes.DWORD]
WTSUnRegisterSessionNotification = wtsapi32.WTSUnRegisterSessionNotification
WTSUnRegisterSessionNotification.restype = wintypes.BOOL
WTSUnRegisterSessionNotification.argtypes = [wintypes.HWND]

# Process integrity
TOKEN_QUERY = 0x0008
TokenElevation = 20


def is_admin() -> bool:
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def set_dpi_awareness() -> None:
    """Try to make the process per-monitor DPI-aware (non-Qt callers only).

    Qt 6 sets its own DPI awareness when QApplication is created; calling this
    before Qt exists makes Qt's own call fail with "Access is denied".
    """
    try:
        fn = user32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = wintypes.BOOL
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == (HANDLE)-4
        if fn(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


# ULONG_PTR is not exposed in ctypes.wintypes on all Python versions.
ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong


# ---------------------------------------------------------------- keyboard input
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
INPUT_KEYBOARD = 1
VK_V = 0x56

# dwExtraInfo marker stamped on every key event MOZHI injects (clipboard paste
# Ctrl+V, Unicode typing). The low-level hook ignores only injected events
# carrying this tag, so legitimate injected input from Remote Desktop, the
# On-Screen Keyboard, PowerToys Keyboard Manager or OEM tools still works.
MOZHI_INJECT_TAG = 0x4D4F5A48  # "MOZH"

GetAsyncKeyState = user32.GetAsyncKeyState
GetAsyncKeyState.restype = ctypes.c_short
GetAsyncKeyState.argtypes = [wintypes.INT]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    """Win32 INPUT. The union holds MOUSEINPUT so sizeof(INPUT) matches the ABI
    (40 bytes on x64, 28 on x86) — using a KEYBDINPUT-only union makes
    SendInput reject the call with ERROR_INVALID_PARAMETER."""

    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


SendInput = user32.SendInput
SendInput.restype = wintypes.UINT
SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]


def send_inputs(inputs: list[INPUT]) -> int:
    """Send a batch of keyboard INPUT structs; returns number accepted."""
    if not inputs:
        return 0
    arr = (INPUT * len(inputs))(*inputs)
    return int(SendInput(len(inputs), arr, ctypes.sizeof(INPUT)))


def key_input(vk: int = 0, scan: int = 0, flags: int = 0,
              extra: int = MOZHI_INJECT_TAG) -> INPUT:
    return INPUT(type=INPUT_KEYBOARD,
                 ki=KEYBDINPUT(vk, scan, flags, 0, extra))


# ---------------------------------------------------------------- elevation
advapi32 = ctypes.windll.advapi32
OpenProcessToken = advapi32.OpenProcessToken
OpenProcessToken.restype = wintypes.BOOL
OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]

GetTokenInformation = advapi32.GetTokenInformation
GetTokenInformation.restype = wintypes.BOOL
GetTokenInformation.argtypes = [
    wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
    wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
]

TokenElevationClass = 20


def is_process_elevated(pid: int) -> bool:
    """True if the process `pid` runs with an elevated (admin) token."""
    if pid <= 0:
        return False
    h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return False
    try:
        tok = wintypes.HANDLE()
        if not OpenProcessToken(h, TOKEN_QUERY, ctypes.byref(tok)):
            return False
        try:
            elevated = wintypes.DWORD(0)
            size = wintypes.DWORD(0)
            ok = GetTokenInformation(
                tok, TokenElevationClass, ctypes.byref(elevated),
                ctypes.sizeof(elevated), ctypes.byref(size),
            )
            return bool(ok and elevated.value)
        finally:
            CloseHandle(tok)
    finally:
        CloseHandle(h)


def get_window_thread_pid(hwnd: int) -> tuple[int, int]:
    """Return (thread_id, process_id) owning `hwnd`."""
    if not hwnd:
        return 0, 0
    pid = wintypes.DWORD(0)
    try:
        tid = GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    except Exception:
        return 0, 0
    return int(tid or 0), int(pid.value)


def get_window_pid(hwnd: int) -> int:
    return get_window_thread_pid(hwnd)[1]


def is_own_window(hwnd: int) -> bool:
    return bool(hwnd) and get_window_pid(hwnd) == int(GetCurrentProcessId())


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


GetGUIThreadInfo = user32.GetGUIThreadInfo
GetGUIThreadInfo.restype = wintypes.BOOL
GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]


def get_focus_hwnd(thread_id: int) -> int:
    """Return the keyboard-focus HWND for a GUI thread (0 if unavailable).

    Password dialogs usually own focus on an ``Edit`` child control while the
    foreground window is the top-level ``#32770`` dialog, so checking only
    GetForegroundWindow() misses them.
    """
    if not thread_id:
        return 0
    try:
        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(GUITHREADINFO)
        if GetGUIThreadInfo(int(thread_id), ctypes.byref(info)):
            return int(info.hwndFocus or 0)
    except Exception:
        pass
    return 0


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]

HOOKPROC = ctypes.WINFUNCTYPE(
    wintypes.LPARAM, wintypes.INT, wintypes.WPARAM, ctypes.POINTER(KBDLLHOOKSTRUCT)
)

SetWindowsHookEx = user32.SetWindowsHookExW
SetWindowsHookEx.restype = wintypes.HHOOK
SetWindowsHookEx.argtypes = [
    wintypes.INT, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD
]

CallNextHookEx = user32.CallNextHookEx
CallNextHookEx.restype = wintypes.LPARAM
CallNextHookEx.argtypes = [
    wintypes.HHOOK, wintypes.INT, wintypes.WPARAM, wintypes.LPARAM
]

UnhookWindowsHookEx = user32.UnhookWindowsHookEx
UnhookWindowsHookEx.restype = wintypes.BOOL
UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]

GetMessage = user32.GetMessageW
GetMessage.restype = wintypes.BOOL
GetMessage.argtypes = [
    ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT
]

TranslateMessage = user32.TranslateMessage
TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]

DispatchMessage = user32.DispatchMessageW
DispatchMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]

PostQuitMessage = user32.PostQuitMessage
PostQuitMessage.argtypes = [wintypes.INT]

GetForegroundWindow = user32.GetForegroundWindow
GetForegroundWindow.restype = wintypes.HWND

SetForegroundWindow = user32.SetForegroundWindow
SetForegroundWindow.restype = wintypes.BOOL
SetForegroundWindow.argtypes = [wintypes.HWND]

IsWindow = user32.IsWindow
IsWindow.restype = wintypes.BOOL
IsWindow.argtypes = [wintypes.HWND]

MapVirtualKeyW = user32.MapVirtualKeyW
MapVirtualKeyW.restype = wintypes.UINT
MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]

GetWindowThreadProcessId = user32.GetWindowThreadProcessId
GetWindowThreadProcessId.restype = wintypes.DWORD
GetWindowThreadProcessId.argtypes = [
    wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
]

OpenProcess = kernel32.OpenProcess
OpenProcess.restype = wintypes.HANDLE
OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

CloseHandle = kernel32.CloseHandle
CloseHandle.argtypes = [wintypes.HANDLE]
CloseHandle.restype = wintypes.BOOL

GetCurrentProcessId = kernel32.GetCurrentProcessId
GetCurrentProcessId.restype = wintypes.DWORD

# Mutex / auto-reset event names for single-instance enforcement
MUTEX_NAME = "Local\\MOZHI_SingleInstance_v1"
SHOW_EVENT_NAME = "Local\\MOZHI_ShowExistingInstance_v1"

CreateEventW = kernel32.CreateEventW
CreateEventW.restype = wintypes.HANDLE
CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]

OpenEventW = kernel32.OpenEventW
OpenEventW.restype = wintypes.HANDLE
OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]

SetEvent = kernel32.SetEvent
SetEvent.restype = wintypes.BOOL
SetEvent.argtypes = [wintypes.HANDLE]

WaitForSingleObject = kernel32.WaitForSingleObject
WaitForSingleObject.restype = wintypes.DWORD
WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]

AllowSetForegroundWindow = user32.AllowSetForegroundWindow
AllowSetForegroundWindow.restype = wintypes.BOOL
AllowSetForegroundWindow.argtypes = [wintypes.DWORD]

EVENT_MODIFY_STATE = 0x0002
ASFW_ANY = 0xFFFFFFFF
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 0x102


_k32_last_error = ctypes.WinDLL("kernel32", use_last_error=True)
_CreateMutexW = _k32_last_error.CreateMutexW
_CreateMutexW.restype = wintypes.HANDLE
_CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
ERROR_ALREADY_EXISTS = 183


def create_single_instance_mutex(name: str = MUTEX_NAME) -> ctypes.wintypes.HANDLE | None:
    """Return a 64-bit-safe mutex handle if we are the first instance, else None.

    A NULL handle (creation failure) is treated as a distinct failure, not as
    "already running"; the caller currently exits in both cases, but this keeps
    the helper honest and testable.
    """
    ctypes.set_last_error(0)
    h = _CreateMutexW(None, False, name)
    if not h:
        return None
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        CloseHandle(h)
        return None
    return h


def create_show_event(name: str = SHOW_EVENT_NAME):
    """Create the auto-reset event the first instance polls for 'show Hub'."""
    try:
        return CreateEventW(None, False, False, name) or None
    except Exception:
        return None


def signal_existing_instance(name: str = SHOW_EVENT_NAME) -> bool:
    """Ask the already-running instance to show/focus its Hub window."""
    try:
        # The second process was just launched by the user, so it may pass on
        # foreground-activation permission to the first instance.
        AllowSetForegroundWindow(ASFW_ANY)
    except Exception:
        pass
    try:
        h = OpenEventW(EVENT_MODIFY_STATE, False, name)
        if not h:
            return False
        try:
            return bool(SetEvent(h))
        finally:
            CloseHandle(h)
    except Exception:
        return False


def wait_show_event(handle, timeout_ms: int = 0) -> bool:
    """True when a show request was signalled (auto-reset consumes it)."""
    if not handle:
        return False
    try:
        return int(WaitForSingleObject(handle, max(0, int(timeout_ms)))) == WAIT_OBJECT_0
    except Exception:
        return False
