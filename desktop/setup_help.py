"""Setting up the BHASHA Chrome extension: where its folder is, the steps to load it, and shortcuts for them.

The desktop app can only click and type in websites through the extension, and Chrome loads an unpacked
extension only when the user adds it by hand. BHASHA.exe carries a copy of the extension and unpacks it to a
fixed folder, so the user needs no separate zip: they point Chrome's "Load unpacked" at that folder.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import winctl

HERE = Path(__file__).resolve().parent
INSTALLED = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BhashaAI" / "extension"

STEPS = [
    "Click “Open Chrome extensions” below (or type chrome://extensions in Chrome’s address bar).",
    "Turn on “Developer mode” at the top right of that page.",
    "Click “Load unpacked” and choose the folder shown below (it holds manifest.json).",
    "Keep this window open. The ● Chrome dot turns green within 30 seconds.",
    "Sign in to Uber, Swiggy and the other sites in that Chrome. BHASHA never types passwords.",
]


def bundled_extension() -> Path:
    """The extension shipped with the app: inside the exe when frozen, else desktop/extension in the repo."""
    base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else HERE
    return base / "extension"


def extension_folder(source: Path | None = None, target: Path = INSTALLED) -> Path:
    """The folder Chrome should load. From the exe, a copy in %LOCALAPPDATA% (the exe's own files vanish when it
    exits, and Chrome keeps loading from the folder it was given); from the repo, desktop/extension itself."""
    source = source or bundled_extension()
    if not getattr(sys, "frozen", False) and source == HERE / "extension":
        return source
    try:
        shutil.copytree(source, target, dirs_exist_ok=True)   # refreshes the files after an update
        return target
    except OSError:
        return source


def steps_text() -> str:
    return "\n".join(f"{i}.  {s}" for i, s in enumerate(STEPS, 1))


def open_extensions_page() -> bool:
    """Open chrome://extensions (a normal link can't open it; Chrome takes it on its command line)."""
    chrome = winctl.chrome_path()
    if not chrome:
        return False
    subprocess.Popen([str(chrome), "chrome://extensions"], creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    return True


def show_folder(folder: Path) -> None:
    """Open the folder in File Explorer, with manifest.json selected."""
    target = folder / "manifest.json"
    subprocess.Popen(["explorer", "/select,", str(target if target.exists() else folder)])
