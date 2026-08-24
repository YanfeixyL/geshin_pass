"""Discover visible Genshin Impact windows without changing focus."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass


USER32 = ctypes.WinDLL("user32", use_last_error=True)

EnumWindows = USER32.EnumWindows
GetWindowTextLengthW = USER32.GetWindowTextLengthW
GetWindowTextW = USER32.GetWindowTextW
IsWindow = USER32.IsWindow
IsWindowVisible = USER32.IsWindowVisible

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
EnumWindows.argtypes = (EnumWindowsProc, wintypes.LPARAM)
EnumWindows.restype = wintypes.BOOL
GetWindowTextLengthW.argtypes = (wintypes.HWND,)
GetWindowTextLengthW.restype = ctypes.c_int
GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
GetWindowTextW.restype = ctypes.c_int
IsWindow.argtypes = (wintypes.HWND,)
IsWindow.restype = wintypes.BOOL
IsWindowVisible.argtypes = (wintypes.HWND,)
IsWindowVisible.restype = wintypes.BOOL


@dataclass(frozen=True)
class GameWindow:
    hwnd: int
    title: str

    @property
    def display_name(self) -> str:
        return self.title


def _looks_like_genshin(title: str) -> bool:
    normalized = title.casefold()
    # Do not match this tool's own title, which also contains "原神".
    return title == "原神" or "genshin impact" in normalized


def enumerate_genshin_windows() -> list[GameWindow]:
    windows: list[GameWindow] = []

    @EnumWindowsProc
    def callback(hwnd: wintypes.HWND, _lparam: wintypes.LPARAM) -> bool:
        if not IsWindowVisible(hwnd):
            return True
        length = GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        GetWindowTextW(hwnd, buffer, length + 1)
        title = buffer.value.strip()
        if title and _looks_like_genshin(title):
            windows.append(GameWindow(int(hwnd), title))
        return True

    if not EnumWindows(callback, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return windows


def is_window_available(hwnd: int) -> bool:
    return bool(IsWindow(hwnd) and IsWindowVisible(hwnd))
