"""Build BHASHA.exe (one file, Windows) and the Chrome-extension zip for a GitHub release.

    backend\\venv\\Scripts\\pip install pyinstaller
    backend\\venv\\Scripts\\python desktop\\build_exe.py

Output in dist\\release\\: BHASHA.exe and BHASHA-extension.zip. The exe talks to the hosted server
(https://150-230-136-206.sslip.io) by default, so it needs no Python, backend or models on the user's PC.
"""
from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "desktop"
OUT = ROOT / "dist" / "release"


def build_exe():
    PyInstaller.__main__.run([
        str(DESKTOP / "bhasha_desktop.py"),
        "--name", "BHASHA",
        "--onefile",
        "--windowed",                                   # a Tk window, no console
        "--paths", str(DESKTOP),
        "--paths", str(ROOT / "backend"),               # planner reuses backend/app/handoff.py (URL builders)
        "--add-data", f"{ROOT / 'backend' / 'app' / 'places_geo.json'};app",
        "--add-data", f"{DESKTOP / 'extension'};extension",   # unpacked by the app for Chrome's "Load unpacked"
        "--hidden-import", "app.handoff",
        "--exclude-module", "torch", "--exclude-module", "onnxruntime", "--exclude-module", "faster_whisper",
        "--exclude-module", "ctranslate2", "--exclude-module", "transformers", "--exclude-module", "matplotlib",
        "--distpath", str(OUT), "--workpath", str(ROOT / "build" / "pyinstaller"), "--specpath", str(ROOT / "build"),
        "--noconfirm", "--clean",
    ])


def zip_extension():
    ext = DESKTOP / "extension"
    version = json.loads((ext / "manifest.json").read_text(encoding="utf-8"))["version"]
    target = OUT / "BHASHA-extension.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(ext.rglob("*")):
            if f.is_file():
                z.write(f, Path("BHASHA-extension") / f.relative_to(ext))
    print(f"extension {version} -> {target}")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    build_exe()
    zip_extension()
    for f in sorted(OUT.iterdir()):
        print(f"{f.name:28} {f.stat().st_size / 1e6:6.1f} MB")
    shutil.rmtree(ROOT / "build", ignore_errors=True)
