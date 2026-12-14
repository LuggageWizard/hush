"""Monitor control over DDC/CI, through the Windows Monitor Configuration API (dxva2.dll).

Deliberately not SC_MONITORPOWER: Windows undoes that on any mouse or key input,
including input sent by automations.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes as wt

from hush.core.power import Display

if sys.platform != "win32":  # pragma: no cover
    raise ImportError("hush.platforms.windows_ddc only runs on Windows")

MONITORENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)


class PHYSICAL_MONITOR(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("handle", wt.HANDLE), ("description", wt.WCHAR * 128)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                ("dwFlags", wt.DWORD), ("szDevice", wt.WCHAR * 32)]


def _fn(dll, name, *argtypes):
    f = getattr(dll, name)
    f.restype, f.argtypes = wt.BOOL, argtypes
    return f


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dxva2 = ctypes.WinDLL("dxva2", use_last_error=True)
EnumDisplayMonitors = _fn(_user32, "EnumDisplayMonitors", wt.HDC, wt.LPVOID, MONITORENUMPROC, wt.LPARAM)
GetMonitorInfoW = _fn(_user32, "GetMonitorInfoW", wt.HMONITOR, ctypes.POINTER(MONITORINFOEXW))
GetMonitorCount = _fn(_dxva2, "GetNumberOfPhysicalMonitorsFromHMONITOR", wt.HMONITOR, ctypes.POINTER(wt.DWORD))
GetMonitors = _fn(_dxva2, "GetPhysicalMonitorsFromHMONITOR", wt.HMONITOR, wt.DWORD,
                  ctypes.POINTER(PHYSICAL_MONITOR))
DestroyPhysicalMonitor = _fn(_dxva2, "DestroyPhysicalMonitor", wt.HANDLE)
SetVCPFeature = _fn(_dxva2, "SetVCPFeature", wt.HANDLE, wt.BYTE, wt.DWORD)
GetVCPFeature = _fn(_dxva2, "GetVCPFeatureAndVCPFeatureReply", wt.HANDLE, wt.BYTE,
                    ctypes.POINTER(ctypes.c_int), ctypes.POINTER(wt.DWORD), ctypes.POINTER(wt.DWORD))


class DdcDisplay(Display):
    def __init__(self, handle, key: str, name: str):
        self.handle, self.key, self.name = handle, key, name

    def read(self, code: int) -> int | None:
        current = wt.DWORD()
        if GetVCPFeature(self.handle, code, None, ctypes.byref(current), None):
            return current.value & 0xFF if code == 0xD6 else current.value
        return None

    def write(self, code: int, value: int) -> bool:
        return bool(SetVCPFeature(self.handle, code, value))

    def close(self) -> None:
        if self.handle is not None:
            DestroyPhysicalMonitor(self.handle)
            self.handle = None


def open_displays() -> list[DdcDisplay]:
    """Every physical monitor Windows shows a picture on. Close each one when done."""
    handles = []

    def callback(hmon, hdc, rect, data):
        handles.append(hmon)
        return True

    if not EnumDisplayMonitors(None, None, MONITORENUMPROC(callback), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    displays = []
    for hmon in handles:
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        count = wt.DWORD()
        if not GetMonitorInfoW(hmon, ctypes.byref(info)) or not GetMonitorCount(hmon, ctypes.byref(count)):
            continue
        monitors = (PHYSICAL_MONITOR * count.value)()
        if not count.value or not GetMonitors(hmon, count.value, monitors):
            continue
        r = info.rcMonitor
        where = f"the {r.right - r.left}x{r.bottom - r.top} monitor at ({r.left}, {r.top})"
        for i, m in enumerate(monitors):
            displays.append(DdcDisplay(m.handle, f"{info.szDevice}#{i}", where))
    return displays
