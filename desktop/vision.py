"""Screen understanding with Qwen3-VL (2B, open model) running locally through llama.cpp's server.

Used as a second check, independent of the Chrome extension's page reading: when the extension says it has
stopped at the final pay/book step (or handed over), the assistant takes a screenshot and asks Qwen3-VL what is
on screen. Everything stays on this computer (the server listens on 127.0.0.1).

Files (downloaded once, see README): %LOCALAPPDATA%\\BhashaAI\\vision\\
    llama\\llama-server.exe                      llama.cpp CPU build (ggml-org/llama.cpp releases)
    Qwen3VL-2B-Instruct-Q4_K_M.gguf               Qwen/Qwen3-VL-2B-Instruct-GGUF (Apache-2.0)
    mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf
"""
from __future__ import annotations

import base64
import io
import os
import re
import subprocess
import time
from pathlib import Path

import requests

DIR = Path(os.environ.get("BHASHA_VISION_DIR", Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BhashaAI" / "vision"))
SERVER = DIR / "llama" / "llama-server.exe"
MODEL = DIR / "Qwen3VL-2B-Instruct-Q4_K_M.gguf"
MMPROJ = DIR / "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"
PORT = int(os.getenv("BHASHA_VISION_PORT", "8081"))
URL = f"http://127.0.0.1:{PORT}"
# Image size drives the time on CPU (measured on a Core 7 150U: 512 px 7 s, 640 px 12 s, 800 px 22 s, 1600 px 87 s),
# so the check looks at a 640-px crop around the button the extension highlighted rather than the whole screen.
SHOT_WIDTH = int(os.getenv("BHASHA_VISION_WIDTH", "640"))


def installed() -> bool:
    return SERVER.exists() and MODEL.exists() and MMPROJ.exists()


class Vision:
    def __init__(self, threads: int | None = None):
        self.proc: subprocess.Popen | None = None
        self.threads = threads or max(2, (os.cpu_count() or 4) - 2)

    def start(self, timeout: float = 120) -> bool:
        if not installed():
            return False
        if self._healthy():
            return True                      # already running (e.g. started by another copy)
        self.proc = subprocess.Popen(
            [str(SERVER), "-m", str(MODEL), "--mmproj", str(MMPROJ), "--host", "127.0.0.1", "--port", str(PORT),
             "-c", "4096", "-t", str(self.threads), "--temp", "0"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        end = time.time() + timeout
        while time.time() < end:
            if self.proc.poll() is not None:
                return False
            if self._healthy():
                return True
            time.sleep(0.5)
        return False

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def _healthy(self) -> bool:
        try:
            return requests.get(f"{URL}/health", timeout=1).status_code == 200
        except requests.RequestException:
            return False

    # -- questions -----------------------------------------------------------------------------------------------
    @staticmethod
    def screenshot(focus: dict | None = None):
        """Screen grab; with focus={"fx", "fy"} (the highlighted button's centre as fractions of the screen),
        a crop of about 45% x 40% of the screen around it, so text stays legible at SHOT_WIDTH."""
        from PIL import ImageGrab
        img = ImageGrab.grab()
        if focus and 0 <= focus.get("fx", -1) <= 1 and 0 <= focus.get("fy", -1) <= 1:
            w, h = img.width * 0.45, img.height * 0.40
            cx, cy = focus["fx"] * img.width, focus["fy"] * img.height
            left, top = min(max(0, cx - w / 2), img.width - w), min(max(0, cy - h * 0.6), img.height - h)
            img = img.crop((round(left), round(top), round(left + w), round(top + h)))
        if img.width > SHOT_WIDTH:
            img = img.resize((SHOT_WIDTH, round(img.height * SHOT_WIDTH / img.width)))
        return img

    def ask(self, question: str, image=None, max_tokens: int = 48) -> tuple[str, float]:
        """Ask about an image (default: a fresh screenshot). Returns (answer, seconds)."""
        image = image or self.screenshot()
        buf = io.BytesIO()
        image.convert("RGB").save(buf, format="JPEG", quality=85)
        data = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        t0 = time.time()
        r = requests.post(f"{URL}/v1/chat/completions", timeout=180, json={
            "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": data}},
                                                      {"type": "text", "text": question}]}],
            "max_tokens": max_tokens, "temperature": 0})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip(), time.time() - t0

    def final_step_check(self, site: str, focus: dict | None = None, image=None) -> dict:
        """Is the screen showing the last step before paying / booking on `site`? {"final": bool|None, "answer", "s"}."""
        q = (f"This is a screenshot of a computer screen showing {site} in a web browser. Is there a button to "
             "pay, place the order, or request/book the ride (for example 'Proceed to Pay', 'Place Order' or "
             "'Request')? Answer YES or NO, then name the button in a few words.")
        ans, secs = self.ask(q, image or self.screenshot(focus))
        verdict = True if re.match(r"\W*yes", ans, re.I) else False if re.match(r"\W*no", ans, re.I) else None
        return {"final": verdict, "answer": ans, "s": round(secs, 1)}

    def describe(self, image=None) -> tuple[str, float]:
        return self.ask("In one short sentence: which app or website is on screen and what step is it on?", image)
