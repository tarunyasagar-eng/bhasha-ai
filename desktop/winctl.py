"""Windows helpers: start Chrome if it is closed, and bring its window to the front when the assistant works in it."""
from __future__ import annotations

import ctypes
import os
import subprocess
from ctypes import wintypes
from pathlib import Path

CHROME_PATHS = [
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
]


def chrome_path() -> Path | None:
    return next((p for p in CHROME_PATHS if p.exists()), None)


def chrome_running() -> bool:
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq chrome.exe", "/NH"], capture_output=True, text=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return "chrome.exe" in r.stdout.lower()


def launch_chrome() -> bool:
    """Start the user's normal Chrome (their profile, sign-ins and the BHASHA extension)."""
    p = chrome_path()
    if not p:
        return False
    subprocess.Popen([str(p)], creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    return True


_user32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None


def _chrome_windows() -> list[int]:
    found = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if not _user32.IsWindowVisible(hwnd):
            return True
        cls = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(hwnd, cls, 64)
        n = _user32.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(n + 1)
        _user32.GetWindowTextW(hwnd, title, n + 1)
        if cls.value == "Chrome_WidgetWin_1" and title.value.endswith("Google Chrome"):
            found.append(hwnd)
        return True
    _user32.EnumWindows(proc(cb), 0)
    return found


def raise_chrome() -> bool:
    """Restore and bring the most recent Chrome window to the front. Windows only lets the app the user is using
    change the foreground window; the assistant is that app right after the hotkey/click, and the brief Alt
    key event is the documented way for it to hand the foreground over."""
    if not _user32:
        return False
    wins = _chrome_windows()
    if not wins:
        return False
    hwnd = wins[0]                      # EnumWindows lists top-level windows in z-order: first = most recent
    if _user32.IsIconic(hwnd):
        _user32.ShowWindow(hwnd, 9)     # SW_RESTORE
    VK_MENU, KEYUP = 0x12, 0x0002
    _user32.keybd_event(VK_MENU, 0, 0, 0)
    _user32.keybd_event(VK_MENU, 0, KEYUP, 0)
    return bool(_user32.SetForegroundWindow(hwnd))
