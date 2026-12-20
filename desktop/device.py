"""Windows controls for DEVICE_CONTROL requests: volume, brightness, Wi-Fi/Bluetooth settings, and opening apps.

Only harmless, reversible actions. Volume uses the media keys (exactly what the keyboard does); brightness uses the
built-in WMI method (laptop screens); Wi-Fi and Bluetooth open their Settings page, because switching radios needs
administrator rights and could cut the connection the assistant itself uses. Apps open from a fixed list.
"""
from __future__ import annotations

import ctypes
import os
import subprocess

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
VK = {"up": 0xAF, "down": 0xAE, "mute": 0xAD}           # VK_VOLUME_UP / DOWN / MUTE
MEDIA_VK = {"pause": 0xB3, "resume": 0xB3, "next": 0xB0}  # VK_MEDIA_PLAY_PAUSE / NEXT_TRACK (Chrome obeys these)


def media_key(action: str) -> bool:
    """The keyboard's media key, for when the Chrome extension is not connected. Play/pause is a toggle."""
    vk = MEDIA_VK.get(action)
    if vk is None:
        return False
    _key(vk)
    return True
APPS = {   # spoken name -> command (only built-in or commonly installed programs; nothing that changes the system)
    "notepad": ["notepad.exe"], "calculator": ["calc.exe"], "calc": ["calc.exe"], "paint": ["mspaint.exe"],
    "chrome": ["cmd", "/c", "start", "", "chrome"], "file explorer": ["explorer.exe"], "explorer": ["explorer.exe"],
    "files": ["explorer.exe"], "settings": ["cmd", "/c", "start", "", "ms-settings:"],
    "camera": ["cmd", "/c", "start", "", "microsoft.windows.camera:"], "word": ["cmd", "/c", "start", "", "winword"],
    "excel": ["cmd", "/c", "start", "", "excel"], "powerpoint": ["cmd", "/c", "start", "", "powerpnt"],
    "vs code": ["cmd", "/c", "start", "", "code"], "whatsapp": ["cmd", "/c", "start", "", "whatsapp:"],
    "spotify": ["cmd", "/c", "start", "", "spotify:"], "task manager": ["taskmgr.exe"],
    "control panel": ["control.exe"],
}
SETTINGS_PAGES = {"wifi": "ms-settings:network-wifi", "bluetooth": "ms-settings:bluetooth",
                  "brightness": "ms-settings:display", "volume": "ms-settings:sound"}


def _key(vk: int, times: int = 1):
    user32 = ctypes.WinDLL("user32")
    for _ in range(times):
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)


def _brightness(delta: int) -> bool:
    ps = ("$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction Stop | Select -First 1;"
          f"$v = [Math]::Max(5, [Math]::Min(100, $m.CurrentBrightness + ({delta})));"
          "Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | "
          "Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{Timeout=1; Brightness=[byte]$v} | Out-Null; $v")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                       creationflags=NO_WINDOW, timeout=20)
    return r.returncode == 0 and r.stdout.strip().isdigit()


def _open(target: list[str]) -> bool:
    try:
        subprocess.Popen(target, creationflags=NO_WINDOW)
        return True
    except OSError:
        return False


def run(setting: str | None, action: str | None, app: str | None) -> tuple[bool, str]:
    """Do it. Returns (done, what happened in a few English words)."""
    setting, action, app = (setting or "").lower(), (action or "").lower(), (app or "").lower().strip()
    if app and (action in ("open", "") or not setting):
        cmd = APPS.get(app)
        if not cmd:
            return False, f"I can't open {app} yet"
        return _open(cmd), f"opened {app}"
    if setting in ("volume", "sound"):
        if action in VK:
            _key(VK[action], 1 if action == "mute" else 5)          # one press = 2%; five = 10%
            return True, {"up": "volume up", "down": "volume down", "mute": "sound muted"}[action]
        if action == "off":
            _key(VK["mute"]); return True, "sound muted"
    if setting == "brightness" and action in ("up", "down"):
        if _brightness(20 if action == "up" else -20):
            return True, f"brightness {action}"
    page = SETTINGS_PAGES.get(setting)
    if page:   # radios (and anything we couldn't change directly): the user flips it in Settings
        return _open(["cmd", "/c", "start", "", page]), f"opened {setting} settings"
    return False, "not sure what to change"


if __name__ == "__main__":       # manual check: python device.py volume up
    import sys
    print(run(*(sys.argv[1:] + [None] * 3)[:3]))
