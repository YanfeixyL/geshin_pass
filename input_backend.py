"""Windows keyboard backends used by the clicker."""

from __future__ import annotations

import ctypes
from ctypes import wintypes


USER32 = ctypes.WinDLL("user32", use_last_error=True)

MAPVK_VK_TO_VSC = 0
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
VK_F = 0x46
VK_F1 = 0x70


PostMessageW = USER32.PostMessageW
PostMessageW.argtypes = (
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
)
PostMessageW.restype = wintypes.BOOL

MapVirtualKeyW = USER32.MapVirtualKeyW
MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
MapVirtualKeyW.restype = wintypes.UINT

GetAsyncKeyState = USER32.GetAsyncKeyState
GetAsyncKeyState.argtypes = (ctypes.c_int,)
GetAsyncKeyState.restype = wintypes.SHORT


def _key_lparam(virtual_key: int, key_up: bool) -> ctypes.c_long:
    scan_code = MapVirtualKeyW(virtual_key, MAPVK_VK_TO_VSC)
    value = 1 | (scan_code << 16)
    if key_up:
        value |= 0xC0000000
    return ctypes.c_long(value)


def send_key_to_window(hwnd: int, virtual_key: int) -> None:
    """Post one key press to a window without changing foreground focus."""
    if not PostMessageW(hwnd, WM_KEYDOWN, virtual_key, _key_lparam(virtual_key, False).value):
        raise ctypes.WinError(ctypes.get_last_error())
    if not PostMessageW(hwnd, WM_KEYUP, virtual_key, _key_lparam(virtual_key, True).value):
        raise ctypes.WinError(ctypes.get_last_error())


def send_f_to_window(hwnd: int) -> None:
    send_key_to_window(hwnd, VK_F)


def send_f1_to_window(hwnd: int) -> None:
    send_key_to_window(hwnd, VK_F1)
