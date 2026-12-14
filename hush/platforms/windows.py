"""Windows backend (Win32 through ctypes, no extra packages).

How it works:
  * One borderless, always-on-top, pure black window per monitor. The windows
    are click-through and never take focus, so automation keeps clicking and
    typing into the apps underneath.
  * By default the windows are left out of screenshots and screen recordings
    (SetWindowDisplayAffinity), so automation that reads the screen still sees
    the apps, not black.
  * Low-level mouse and keyboard hooks watch all input. Input carrying the
    LLMHF_INJECTED / LLKHF_INJECTED flag (sent by software) is ignored. A real
    click or key press wakes the screens and is swallowed so it doesn't land
    in the app underneath.
  * An emergency exit hotkey (RegisterHotKey) works even if Windows drops the
    hooks; the hooks are also reinstalled every few seconds.
  * The monitors themselves go into standby over DDC/CI (windows_ddc.py), on a
    separate thread so the hooks stay fast.
"""

from __future__ import annotations

import ctypes
import sys
import time
import traceback
from ctypes import wintypes as wt

from hush.core.layout import Rect, layout_changed, overlay_rects
from hush.core.options import Hotkey, Options, parse_hotkey
from hush.core.policy import LEFT, MIDDLE, RIGHT, X1, X2, InputEvent, Kind
from hush.core.power import MonitorPower
from hush.core.session import ERROR, Session, WakeResult
from hush.platforms.base import Backend
from hush.platforms.windows_ddc import open_displays

if sys.platform != "win32":  # pragma: no cover
    raise ImportError("hush.platforms.windows only runs on Windows")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wt.POINT), ("mouseData", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON), ("hCursor", wt.HICON),
                ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]


def _fn(dll, name, restype, *argtypes):
    f = getattr(dll, name)
    f.restype, f.argtypes = restype, argtypes
    return f


SetWindowsHookExW = _fn(user32, "SetWindowsHookExW", wt.HHOOK, ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD)
CallNextHookEx = _fn(user32, "CallNextHookEx", LRESULT, wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM)
UnhookWindowsHookEx = _fn(user32, "UnhookWindowsHookEx", wt.BOOL, wt.HHOOK)
GetModuleHandleW = _fn(kernel32, "GetModuleHandleW", wt.HMODULE, wt.LPCWSTR)
GetCurrentThreadId = _fn(kernel32, "GetCurrentThreadId", wt.DWORD)
SetThreadExecutionState = _fn(kernel32, "SetThreadExecutionState", wt.DWORD, wt.DWORD)
RegisterClassExW = _fn(user32, "RegisterClassExW", wt.ATOM, ctypes.POINTER(WNDCLASSEXW))
CreateWindowExW = _fn(user32, "CreateWindowExW", wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                      ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                      wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID)
DestroyWindow = _fn(user32, "DestroyWindow", wt.BOOL, wt.HWND)
ShowWindow = _fn(user32, "ShowWindow", wt.BOOL, wt.HWND, ctypes.c_int)
SetWindowPos = _fn(user32, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                   ctypes.c_int, ctypes.c_int, wt.UINT)
SetLayeredWindowAttributes = _fn(user32, "SetLayeredWindowAttributes", wt.BOOL, wt.HWND, wt.DWORD, wt.BYTE, wt.DWORD)
SetWindowDisplayAffinity = _fn(user32, "SetWindowDisplayAffinity", wt.BOOL, wt.HWND, wt.DWORD)
DefWindowProcW = _fn(user32, "DefWindowProcW", LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
GetMessageW = _fn(user32, "GetMessageW", wt.BOOL, ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT)
TranslateMessage = _fn(user32, "TranslateMessage", wt.BOOL, ctypes.POINTER(wt.MSG))
DispatchMessageW = _fn(user32, "DispatchMessageW", LRESULT, ctypes.POINTER(wt.MSG))
PostThreadMessageW = _fn(user32, "PostThreadMessageW", wt.BOOL, wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)
SetTimer = _fn(user32, "SetTimer", ULONG_PTR, wt.HWND, ULONG_PTR, wt.UINT, wt.LPVOID)
KillTimer = _fn(user32, "KillTimer", wt.BOOL, wt.HWND, ULONG_PTR)
RegisterHotKey = _fn(user32, "RegisterHotKey", wt.BOOL, wt.HWND, ctypes.c_int, wt.UINT, wt.UINT)
UnregisterHotKey = _fn(user32, "UnregisterHotKey", wt.BOOL, wt.HWND, ctypes.c_int)
EnumDisplayMonitors = _fn(user32, "EnumDisplayMonitors", wt.BOOL, wt.HDC, wt.LPVOID, MONITORENUMPROC, wt.LPARAM)
LoadCursorW = _fn(user32, "LoadCursorW", wt.HICON, wt.HINSTANCE, wt.LPVOID)
GetStockObject = _fn(gdi32, "GetStockObject", wt.HGDIOBJ, ctypes.c_int)
try:
    SetThreadDpiAwarenessContext = _fn(user32, "SetThreadDpiAwarenessContext", wt.LPVOID, wt.LPVOID)
except AttributeError:  # pragma: no cover - older than Windows 10 1607
    SetThreadDpiAwarenessContext = None

# Constants
WH_KEYBOARD_LL, WH_MOUSE_LL, HC_ACTION = 13, 14, 0
LLKHF_LOWER_IL_INJECTED, LLKHF_INJECTED = 0x02, 0x10
LLMHF_INJECTED, LLMHF_LOWER_IL_INJECTED = 0x01, 0x02
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_MOUSEMOVE, WM_MOUSEWHEEL, WM_MOUSEHWHEEL = 0x200, 0x20A, 0x20E
WM_LBUTTONDOWN, WM_LBUTTONUP = 0x201, 0x202
WM_RBUTTONDOWN, WM_RBUTTONUP = 0x204, 0x205
WM_MBUTTONDOWN, WM_MBUTTONUP = 0x207, 0x208
WM_XBUTTONDOWN, WM_XBUTTONUP = 0x20B, 0x20C
WM_TIMER, WM_HOTKEY, WM_NCHITTEST, WM_MOUSEACTIVATE = 0x113, 0x312, 0x84, 0x21
WM_APP_WAKE = 0x8000 + 1
HTTRANSPARENT, MA_NOACTIVATE = -1, 3
WS_POPUP = 0x80000000
WS_EX_TOPMOST, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = 0x08, 0x20, 0x80
WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x80000, 0x08000000
LWA_ALPHA = 0x2
WDA_EXCLUDEFROMCAPTURE = 0x11
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x2, 0x10, 0x40
BLACK_BRUSH, IDC_ARROW = 4, 32512
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x1, 0x2
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
ERROR_CLASS_ALREADY_EXISTS = 1410
HOTKEY_ID = 0x4855  # 'HU'
CLASS_NAME = "LuggageWizard.Hush.Overlay"

_MOD_FLAGS = {"alt": MOD_ALT, "ctrl": MOD_CONTROL, "shift": MOD_SHIFT, "win": MOD_WIN}
_NAMED_VK = {"pause": 0x13, "scrolllock": 0x91, "insert": 0x2D, "delete": 0x2E, "home": 0x24,
             "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "space": 0x20, "backspace": 0x08,
             "tab": 0x09, "enter": 0x0D, "escape": 0x1B}

_KEY_MESSAGES = {WM_KEYDOWN: Kind.KEY_DOWN, WM_SYSKEYDOWN: Kind.KEY_DOWN,
                 WM_KEYUP: Kind.KEY_UP, WM_SYSKEYUP: Kind.KEY_UP}
_MOUSE_MESSAGES = {
    WM_LBUTTONDOWN: (Kind.BUTTON_DOWN, LEFT), WM_LBUTTONUP: (Kind.BUTTON_UP, LEFT),
    WM_RBUTTONDOWN: (Kind.BUTTON_DOWN, RIGHT), WM_RBUTTONUP: (Kind.BUTTON_UP, RIGHT),
    WM_MBUTTONDOWN: (Kind.BUTTON_DOWN, MIDDLE), WM_MBUTTONUP: (Kind.BUTTON_UP, MIDDLE),
    WM_XBUTTONDOWN: (Kind.BUTTON_DOWN, None), WM_XBUTTONUP: (Kind.BUTTON_UP, None),
    WM_MOUSEMOVE: (Kind.MOVE, 0), WM_MOUSEWHEEL: (Kind.WHEEL, 0), WM_MOUSEHWHEEL: (Kind.WHEEL, 0),
}


# ------------------------------------------------- pure translation helpers

def keyboard_event(message: int, vk: int, flags: int, now: float):
    """Turn a low-level keyboard hook message into an InputEvent (None if not a key message)."""
    kind = _KEY_MESSAGES.get(message)
    if kind is None:
        return None
    injected = bool(flags & (LLKHF_INJECTED | LLKHF_LOWER_IL_INJECTED))
    return InputEvent(kind, now, injected, vk)


def mouse_event(message: int, flags: int, mouse_data: int, now: float):
    """Turn a low-level mouse hook message into an InputEvent (None if unknown)."""
    entry = _MOUSE_MESSAGES.get(message)
    if entry is None:
        return None
    kind, code = entry
    if code is None:  # X buttons: which one is in the high word of mouseData
        code = X2 if (mouse_data >> 16) & 0xFFFF == 2 else X1
    injected = bool(flags & (LLMHF_INJECTED | LLMHF_LOWER_IL_INJECTED))
    return InputEvent(kind, now, injected, code)


def hotkey_codes(hotkey: Hotkey) -> tuple[int, int]:
    """(modifier flags, virtual key) for RegisterHotKey."""
    mods = MOD_NOREPEAT
    for m in hotkey.modifiers:
        mods |= _MOD_FLAGS[m]
    key = hotkey.key
    if len(key) == 1:
        vk = ord(key.upper())
    elif key.startswith("f") and key[1:].isdigit():
        vk = 0x70 + int(key[1:]) - 1
    else:
        vk = _NAMED_VK[key]
    return mods, vk


# ------------------------------------------------------------------ helpers

class _PerMonitorDpi:
    """Use real pixel coordinates on this thread only (tkinter keeps its own setting)."""

    def __enter__(self):
        self.old = None
        if SetThreadDpiAwarenessContext:
            self.old = SetThreadDpiAwarenessContext(wt.LPVOID(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2))
        return self

    def __exit__(self, *exc):
        if self.old:
            SetThreadDpiAwarenessContext(wt.LPVOID(self.old))
        return False


def _enum_monitors() -> list[Rect]:
    found = []

    def callback(hmon, hdc, rect_ptr, data):
        r = rect_ptr.contents
        found.append(Rect(r.left, r.top, r.right, r.bottom))
        return True

    if not EnumDisplayMonitors(None, None, MONITORENUMPROC(callback), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return found


@WNDPROC
def _overlay_wndproc(hwnd, msg, wparam, lparam):
    if msg == WM_NCHITTEST:
        return HTTRANSPARENT  # let the mouse fall through to the window underneath
    if msg == WM_MOUSEACTIVATE:
        return MA_NOACTIVATE
    return DefWindowProcW(hwnd, msg, wparam, lparam)


_class_registered = False


def _register_class(hinstance) -> None:
    global _class_registered
    if _class_registered:
        return
    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = _overlay_wndproc
    wc.hInstance = hinstance
    wc.hCursor = LoadCursorW(None, wt.LPVOID(IDC_ARROW))
    wc.hbrBackground = GetStockObject(BLACK_BRUSH)
    wc.lpszClassName = CLASS_NAME
    if not RegisterClassExW(ctypes.byref(wc)):
        err = ctypes.get_last_error()
        if err != ERROR_CLASS_ALREADY_EXISTS:
            raise ctypes.WinError(err)
    _class_registered = True


# ------------------------------------------------------------------ backend

class WindowsBackend(Backend):
    name = "windows"

    def list_monitors(self) -> list[Rect]:
        with _PerMonitorDpi():
            return _enum_monitors()

    def hotkey_available(self, hotkey: Hotkey) -> bool:
        mods, vk = hotkey_codes(hotkey)
        if RegisterHotKey(None, HOTKEY_ID, mods, vk):
            UnregisterHotKey(None, HOTKEY_ID)
            return True
        return False

    def run_overlay(self, options: Options, on_ready=None) -> WakeResult:
        return _Overlay(options).run(on_ready)


class _Overlay:
    def __init__(self, options: Options):
        self.options = options.validate()
        self.hinstance = GetModuleHandleW(None)
        self.thread_id = GetCurrentThreadId()
        self.windows: list[int] = []
        self.monitors: list[Rect] = []
        self.hooks: list[int] = []
        self.session: Session | None = None
        self.warnings: list[str] = []
        self.hook_error: str | None = None
        self.power: MonitorPower | None = None
        # Keep the callbacks alive for as long as the hooks exist.
        self._kb_proc = HOOKPROC(self._keyboard_hook)
        self._mouse_proc = HOOKPROC(self._mouse_hook)

    # ---- hooks (keep these fast: Windows drops hooks that answer slowly)

    def _handle(self, event) -> bool:
        if event is None or self.session is None:
            return False
        was_over = self.session.over
        decision = self.session.on_input(event)
        if decision.wake and not was_over:
            PostThreadMessageW(self.thread_id, WM_APP_WAKE, 0, 0)
        return decision.swallow

    def _keyboard_hook(self, code, wparam, lparam):
        try:
            if code == HC_ACTION:
                k = KBDLLHOOKSTRUCT.from_address(lparam)
                if self._handle(keyboard_event(wparam, k.vkCode, k.flags, time.monotonic())):
                    return 1
        except Exception:  # never let an error break the user's keyboard
            self.hook_error = traceback.format_exc()
        return CallNextHookEx(None, code, wparam, lparam)

    def _mouse_hook(self, code, wparam, lparam):
        try:
            if code == HC_ACTION:
                m = MSLLHOOKSTRUCT.from_address(lparam)
                if self._handle(mouse_event(wparam, m.flags, m.mouseData, time.monotonic())):
                    return 1
        except Exception:
            self.hook_error = traceback.format_exc()
        return CallNextHookEx(None, code, wparam, lparam)

    def _install_hooks(self) -> None:
        new = []
        for kind, proc in ((WH_KEYBOARD_LL, self._kb_proc), (WH_MOUSE_LL, self._mouse_proc)):
            h = SetWindowsHookExW(kind, proc, self.hinstance, 0)
            if not h:
                for x in new:
                    UnhookWindowsHookEx(x)
                raise ctypes.WinError(ctypes.get_last_error())
            new.append(h)
        old, self.hooks = self.hooks, new  # new hooks are live before the old ones go
        for h in old:
            UnhookWindowsHookEx(h)

    def _remove_hooks(self) -> None:
        for h in self.hooks:
            UnhookWindowsHookEx(h)
        self.hooks = []

    # ---- windows

    def _show_windows(self) -> None:
        self.monitors = _enum_monitors()
        ex = WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
        for r in overlay_rects(self.monitors):
            hwnd = CreateWindowExW(ex, CLASS_NAME, "Hush", WS_POPUP, r.left, r.top, r.width, r.height,
                                   None, None, self.hinstance, None)
            if not hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            self.windows.append(hwnd)
            SetLayeredWindowAttributes(hwnd, 0, 255, LWA_ALPHA)
            if self.options.hide_from_capture and not SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE):
                msg = "couldn't hide the black screens from screenshots (needs Windows 10 2004 or newer)"
                if msg not in self.warnings:
                    self.warnings.append(msg)
            ShowWindow(hwnd, SW_SHOWNOACTIVATE)
            SetWindowPos(hwnd, HWND_TOPMOST, r.left, r.top, r.width, r.height, SWP_NOACTIVATE | SWP_SHOWWINDOW)

    def _hide_windows(self) -> None:
        for hwnd in self.windows:
            ShowWindow(hwnd, SW_HIDE)
            DestroyWindow(hwnd)
        self.windows = []

    def _raise_windows(self) -> None:
        for hwnd in self.windows:
            SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

    # ---- main loop

    def run(self, on_ready=None) -> WakeResult:
        result = None
        try:
            result = self._run(on_ready)
            return result
        finally:  # the hooks are gone by now, so waiting for slow monitors can't hold up input
            if self.power:
                warnings = self.power.finish()
                if result:
                    result.warnings.extend(warnings)

    def _run(self, on_ready=None) -> WakeResult:
        hotkey_registered = False
        timer = 0
        screens = 0
        dpi = _PerMonitorDpi().__enter__()
        try:
            _register_class(self.hinstance)
            mods, vk = hotkey_codes(parse_hotkey(self.options.hotkey))
            if not RegisterHotKey(None, HOTKEY_ID, mods, vk):
                return WakeResult(ERROR, f"the emergency exit hotkey {parse_hotkey(self.options.hotkey)} "
                                         "is already used by another app; pick a different one")
            hotkey_registered = True
            if self.options.keep_awake:
                SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)

            self._show_windows()
            screens = len(self.windows)
            self.session = Session(self.options, time.monotonic())
            self._install_hooks()
            timer = SetTimer(None, 0, 50, None)
            if not timer:  # without ticks nothing could end the hush
                raise ctypes.WinError(ctypes.get_last_error())
            if on_ready:
                on_ready(overlay_rects(self.monitors))
            if self.options.monitors_off:
                self.power = MonitorPower(open_displays)
                self.power.start()

            msg = wt.MSG()
            while True:
                got = GetMessageW(ctypes.byref(msg), None, 0, 0)
                if got in (0, -1):
                    self.session.on_error(time.monotonic(), "the message loop stopped unexpectedly")
                    break
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    self.session.on_hotkey(time.monotonic())
                elif msg.message == WM_APP_WAKE:
                    self._hide_windows()
                else:
                    TranslateMessage(ctypes.byref(msg))
                    DispatchMessageW(ctypes.byref(msg))
                if msg.message not in (WM_TIMER, WM_HOTKEY, WM_APP_WAKE):
                    continue

                if self.hook_error and not self.session.over:
                    self.session.on_error(time.monotonic(), "input hook failed: " +
                                          self.hook_error.strip().splitlines()[-1])
                tick = self.session.tick(time.monotonic())
                if tick.hide and self.power:
                    self.power.wake()
                if tick.hide and self.windows:
                    self._hide_windows()
                if tick.quit:
                    break
                if tick.rehook:
                    self._install_hooks()
                if tick.check_monitors:
                    now_monitors = _enum_monitors()
                    if layout_changed(self.monitors, now_monitors):
                        self._hide_windows()
                        self._show_windows()
                        screens = max(screens, len(self.windows))
                if tick.raise_windows:
                    self._raise_windows()

            return self.session.result(time.monotonic(), screens, self.warnings)
        except Exception as exc:
            detail = f"{type(exc).__name__}: {exc}"
            if self.session:
                self.session.on_error(time.monotonic(), detail)
                return self.session.result(time.monotonic(), screens, self.warnings)
            return WakeResult(ERROR, detail, 0.0, screens, self.warnings)
        finally:
            if self.power:
                self.power.wake()
            self._remove_hooks()
            self._hide_windows()
            if timer:
                KillTimer(None, timer)
            if hotkey_registered:
                UnregisterHotKey(None, HOTKEY_ID)
            if self.options.keep_awake:
                SetThreadExecutionState(ES_CONTINUOUS)
            dpi.__exit__(None, None, None)
