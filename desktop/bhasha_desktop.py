"""BHASHA AI desktop assistant.

    backend\\venv\\Scripts\\python desktop\\bhasha_desktop.py          (the backend must be running; see README)

Press Ctrl+Alt+B (or the mic button) and speak in Telugu, Hindi, Kannada, English or a mix. The request goes to
the BHASHA backend (our Whisper + MuRIL models, on this computer by default), then the assistant carries it out:
in Chrome through the BHASHA extension (Swiggy, Uber, Google Maps) or in Windows (reminders). It always stops
before the final pay / book step, which the user presses.
"""
from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import ttk

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audio  # noqa: E402
import planner  # noqa: E402
import reminders  # noqa: E402
import vision  # noqa: E402
import winctl  # noqa: E402
import device  # noqa: E402
import setup_help  # noqa: E402
from bridge import Bridge  # noqa: E402
from messages import say  # noqa: E402

# Where the speech + understanding models run. "server": our own Oracle server (about 2 s per request); "local":
# this computer (private and offline, but 12-14 s per request on a laptop CPU on battery).
SERVERS = {"server": os.getenv("BHASHA_SERVER", "https://150-230-136-206.sslip.io").rstrip("/"),
           "local": os.getenv("BHASHA_LOCAL", "http://127.0.0.1:8000").rstrip("/")}
MODES = [("Server (fast)", "server"), ("This laptop (private)", "local")]
SETTINGS = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BhashaAI" / "settings.json"


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(**kw):
    s = {**load_settings(), **kw}
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(s), encoding="utf-8")
HOTKEY = os.getenv("BHASHA_HOTKEY", "ctrl+alt+b")   # Ctrl+Alt+Space is taken by the Claude app
LANGS = [("Auto", "auto"), ("తెలుగు", "te"), ("हिन्दी", "hi"), ("ಕನ್ನಡ", "kn"), ("English", "en")]
DONE_KEYS = {"final_step": None, "page_open": "page_open", "sign_in": "sign_in", "address": "address",
             "cart_has_other_restaurant": "cart_has_other_restaurant", "vehicle_unavailable": "vehicle_unavailable",
             "no_match": "no_match", "no_results": "no_match", "orders_open": "orders_open", "cancel_here": "cancel_here",
             "site_message": "site_message", "form_partly_filled": "form_partly_filled", "press_play": "press_play"}
NOTE_KEYS = {"amazon_search", "message_typed", "message_pick_chat"}
SITE_NAMES = {"swiggy": "Swiggy", "zomato": "Zomato", "blinkit": "Blinkit", "zepto": "Zepto", "uber": "Uber",
              "redbus": "redBus", "irctc": "IRCTC", "maps": "Google Maps", "flipkart": "Flipkart", "amazon": "Amazon",
              "bookmyshow": "BookMyShow", "youtube": "YouTube", "whatsapp": "WhatsApp"}
CHECKED_SITES = {"swiggy", "zomato", "blinkit", "zepto", "uber", "flipkart"}      # sites with a pay/book button to verify on screen
TEAL, INK, MUTED, BG = "#0d9488", "#0f172a", "#64748b", "#f8fafc"


ASK_EN = {"from_location": "Where are you starting from?", "to_location": "Where do you want to go?",
          "items": "What should I order?", "reminder_text": "What should I remind you about?",
          "reminder_datetime": "At what time?"}


def goal_text(r: dict) -> str:
    """What the any-website helper is told: the user's words plus what BHASHA understood."""
    said = " / ".join(x for x in (r.get("transcript"), r.get("romanized")) if x)
    slots = ", ".join(f"{k}={v}" for k, v in (r.get("slots") or {}).items() if v not in (None, [], ""))
    return f"{said}  (understood as {r.get('intent')}: {slots})" if slots else f"{said}  (understood as {r.get('intent')})"


def english_prompt(r: dict) -> str:
    """English version of the backend's reply, spoken when Windows has no voice for the user's language."""
    if (r.get("reply_language") or "en").startswith("en"):
        return r.get("reply") or ""
    missing = r.get("missing_fields") or []
    if r.get("status") == "needs_info" and missing:
        return " ".join(ASK_EN.get(m, "") for m in missing[:2]).strip() or "Please tell me a little more."
    if r.get("status") == "nothing_pending":
        return "There's nothing waiting for a yes right now. What would you like to do?"
    if r.get("status") == "cancelled":
        return "Okay, I won't do that."
    return "Sorry, I didn't get that. Please say it again."


class App:
    def __init__(self, root: tk.Tk):
        self.root, self.q = root, queue.Queue()
        self.session = "desk-" + uuid.uuid4().hex[:8]
        cfg = load_settings()
        self.lang = cfg.get("lang", "auto")                 # remembered: Auto can confuse Telugu and Hindi
        self.mode = cfg.get("mode", os.getenv("BHASHA_MODE", "server"))
        planner.CITY = cfg.get("city", os.getenv("BHASHA_CITY", "hyderabad"))   # Zomato / BookMyShow pages are per city
        planner.CONTACTS = cfg.get("contacts", {})          # WhatsApp numbers the user added (name -> number)
        self.pending_task: dict | None = None
        self.reply_lang = "en"
        self.busy = False
        self.stop_rec = threading.Event()
        self.last_site: str | None = None
        self.tasks: dict[str, dict] = {}
        self.agent_on = False                          # the server has the any-website helper (GEMINI_API_KEY set)
        self.native_voice = False                      # the server can speak Telugu / Kannada / Hindi
        self.agent_hist: dict[str, list] = {}
        self.goal = ""
        self.pending_reminder: dict | None = None
        self.setup_win: tk.Toplevel | None = None
        self.setup_state: tk.Label | None = None
        self.setup_shown = False
        self._build()
        self.bridge = Bridge(lambda m: self.q.put(("bridge", m))).start()
        if self.bridge.error:
            self.log("The assistant is already running (port 8765 busy). Close the other window.")
        self._hotkey()
        threading.Thread(target=self._check_backend, daemon=True).start()
        self.vision = vision.Vision(threads=4) if os.getenv("BHASHA_VISION", "1") != "0" else None
        if self.vision:
            threading.Thread(target=lambda: self.q.put(("vision", self.vision.start())), daemon=True).start()
        root.after(100, self._pump)
        root.after(15000, self._setup_hint)

    # -- window --------------------------------------------------------------------------------------------------
    def _build(self):
        r = self.root
        r.title("BHASHA AI")
        r.configure(bg=BG)
        r.geometry("420x620")
        r.attributes("-topmost", True)
        st = ttk.Style()
        st.theme_use("clam")
        st.configure("TCombobox", padding=4)

        top = tk.Frame(r, bg=BG)
        top.pack(fill="x", padx=16, pady=(14, 4))
        tk.Label(top, text="BHASHA AI", font=("Segoe UI Semibold", 16), fg=INK, bg=BG).pack(side="left")
        self.ext_dot = tk.Label(top, text="● Chrome", font=("Segoe UI", 9), fg="#dc2626", bg=BG, cursor="hand2")
        self.ext_dot.pack(side="right")
        self.ext_dot.bind("<Button-1>", lambda e: self._setup_dialog())
        self.api_dot = tk.Label(top, text="● models", font=("Segoe UI", 9), fg=MUTED, bg=BG)
        self.api_dot.pack(side="right", padx=8)
        self.vis_dot = tk.Label(top, text="● vision", font=("Segoe UI", 9), fg=MUTED, bg=BG)
        self.vis_dot.pack(side="right")

        row = tk.Frame(r, bg=BG)
        row.pack(fill="x", padx=16, pady=4)
        tk.Label(row, text="Language", font=("Segoe UI", 10), fg=MUTED, bg=BG).pack(side="left")
        self.lang_box = ttk.Combobox(row, values=[n for n, _ in LANGS], state="readonly", width=10)
        self.lang_box.current([c for _, c in LANGS].index(self.lang) if self.lang in [c for _, c in LANGS] else 0)
        self.lang_box.bind("<<ComboboxSelected>>", lambda e: self._set_lang(LANGS[self.lang_box.current()][1]))
        self.lang_box.pack(side="left", padx=8)
        self.mode_box = ttk.Combobox(row, values=[n for n, _ in MODES], state="readonly", width=18)
        self.mode_box.current([c for _, c in MODES].index(self.mode) if self.mode in SERVERS else 0)
        self.mode_box.bind("<<ComboboxSelected>>", lambda e: self._set_mode(MODES[self.mode_box.current()][1]))
        self.mode_box.pack(side="right")
        tk.Button(row, text="Set up", command=self._setup_dialog, bd=0, padx=8, bg="#e2e8f0", fg=INK,
                  font=("Segoe UI", 9), cursor="hand2").pack(side="right", padx=(6, 0))
        tk.Button(row, text="Contacts", command=self._contacts_dialog, bd=0, padx=8, bg="#e2e8f0", fg=INK,
                  font=("Segoe UI", 9), cursor="hand2").pack(side="right", padx=6)

        self.mic = tk.Button(r, text="🎤  Speak", font=("Segoe UI Semibold", 14), fg="white", bg=TEAL, bd=0,
                             activebackground="#0f766e", activeforeground="white", cursor="hand2",
                             command=self.toggle_listen)
        self.mic.pack(fill="x", padx=16, pady=(10, 2), ipady=10)
        tk.Label(r, text=f"or press {HOTKEY.replace('+', ' + ').title()}", font=("Segoe UI", 9), fg=MUTED,
                 bg=BG).pack()
        self.level = tk.Canvas(r, height=6, bg="#e2e8f0", highlightthickness=0)
        self.level.pack(fill="x", padx=16, pady=(6, 8))
        self.level_bar = self.level.create_rectangle(0, 0, 0, 6, fill=TEAL, width=0)

        self.status = tk.Label(r, text="Ready", font=("Segoe UI", 10), fg=MUTED, bg=BG, anchor="w")
        self.status.pack(fill="x", padx=16)
        self.heard = tk.Label(r, text="", font=("Nirmala UI", 12), fg=INK, bg=BG, wraplength=385, justify="left",
                              anchor="w")
        self.heard.pack(fill="x", padx=16, pady=(6, 0))
        self.meta = tk.Label(r, text="", font=("Consolas", 9), fg=MUTED, bg=BG, wraplength=385, justify="left",
                             anchor="w")
        self.meta.pack(fill="x", padx=16)
        self.reply = tk.Label(r, text="", font=("Nirmala UI", 12, "bold"), fg=TEAL, bg=BG, wraplength=385,
                              justify="left", anchor="w")
        self.reply.pack(fill="x", padx=16, pady=(8, 4))

        self.actions = tk.Frame(r, bg=BG)
        self.actions.pack(fill="x", padx=16, pady=4)

        typed = tk.Frame(r, bg=BG)
        typed.pack(fill="x", padx=16, pady=(4, 6))
        self.entry = tk.Entry(typed, font=("Nirmala UI", 11), relief="solid", bd=1)
        self.entry.pack(side="left", fill="x", expand=True, ipady=4)
        self.entry.bind("<Return>", lambda e: self.send_text())
        tk.Button(typed, text="Send", command=self.send_text, bd=0, bg="#e2e8f0", padx=10).pack(side="left", padx=(6, 0))

        tk.Label(r, text="Steps", font=("Segoe UI Semibold", 10), fg=INK, bg=BG, anchor="w").pack(fill="x", padx=16)
        self.steps = tk.Listbox(r, font=("Segoe UI", 9), height=8, bd=0, highlightthickness=0, bg="white", fg=INK)
        self.steps.pack(fill="both", expand=True, padx=16, pady=(2, 14))

    def log(self, text: str):
        self.steps.insert("end", f"{datetime.now():%H:%M:%S}  {text}")
        self.steps.see("end")

    def set_status(self, text: str):
        self.status.config(text=text)

    def _clear_actions(self):
        for w in self.actions.winfo_children():
            w.destroy()

    def _button(self, text, cmd, primary=False):
        tk.Button(self.actions, text=text, command=cmd, bd=0, padx=12, pady=6, cursor="hand2",
                  bg=TEAL if primary else "#e2e8f0", fg="white" if primary else INK,
                  font=("Segoe UI Semibold" if primary else "Segoe UI", 10)).pack(side="left", padx=(0, 8))

    # -- background helpers --------------------------------------------------------------------------------------
    def _hotkey(self):
        try:
            import keyboard
            keyboard.add_hotkey(HOTKEY, lambda: self.q.put(("hotkey", None)))
        except Exception as e:  # keyboard hooks can be unavailable (e.g. some remote sessions)
            self.log(f"Hotkey unavailable ({e}); use the button.")

    @property
    def api(self) -> str:
        return SERVERS.get(self.mode, SERVERS["local"])

    def _set_lang(self, lang: str):
        self.lang = lang
        save_settings(lang=lang)

    def _set_mode(self, mode: str):
        self.mode = mode
        save_settings(mode=mode)
        threading.Thread(target=self._check_backend, daemon=True).start()

    def _check_backend(self):
        def ok(url):
            try:
                h = requests.get(f"{url}/api/health", timeout=6).json()
                if url == self.api:
                    self.agent_on = bool(h.get("any_website_agent"))
                    self.native_voice = bool(h.get("native_voice"))
                return h.get("status") == "healthy"
            except (requests.RequestException, ValueError):
                return False
        if ok(self.api):
            return self.q.put(("api", (True, self.mode)))
        other = "local" if self.mode == "server" else "server"
        self.q.put(("api", (ok(SERVERS[other]) and other, self.mode)))

    def _pump(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                getattr(self, f"_on_{kind}")(data)
        except queue.Empty:
            pass
        self.root.after(80, self._pump)

    def _on_api(self, res):
        ok, wanted = res
        if ok is True:
            self.api_dot.config(fg=TEAL)
            self.log(f"Models: {dict((c, n) for n, c in MODES)[wanted]} ({self.api})")
        elif ok:                                   # the other one works: switch to it
            self.mode = ok
            self.mode_box.current([c for _, c in MODES].index(ok))
            self.api_dot.config(fg=TEAL)
            self.log(f"{wanted} models not reachable; using {ok} ({self.api})")
        else:
            self.api_dot.config(fg="#dc2626")
            self.log("Models not reachable: no internet for the server, and the local backend isn't running.")

    def _on_vision(self, ok):
        self.vision_ok = bool(ok)
        # Optional extra: a local vision model double-checks the final button. Off is not an error (it needs a
        # 1.6 GB download), so it shows grey, not red.
        self.vis_dot.config(fg=TEAL if ok else MUTED, text="● vision" if ok else "○ vision off")
        self.log("Qwen3-VL screen checks ready" if ok else
                 "Optional screen check (vision) is off: it needs a 1.6 GB download. Everything else works.")

    def _screen_check(self, site: str, extension_says_final: bool, focus: dict | None = None):
        """Second opinion from Qwen3-VL on what is actually on screen, after the extension hands over."""
        if not getattr(self, "vision_ok", False):
            return

        def work():
            time.sleep(1.2)                      # let the page settle and the highlight appear
            try:
                self.q.put(("vision_result", (site, extension_says_final, self.vision.final_step_check(site, focus))))
            except Exception as e:
                self.q.put(("error", f"Screen check failed: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _on_vision_result(self, data):
        site, ext_final, res = data
        self.log(f"   screen check (Qwen3-VL, {res['s']} s): {res['answer'][:70]}")
        if ext_final and res["final"] is False:
            self.set_status("Please check the screen: the final button isn't clearly visible.")

    def _on_hotkey(self, _):
        self.root.deiconify()
        self.toggle_listen()

    def _on_level(self, v):
        self.level.coords(self.level_bar, 0, 0, int(self.level.winfo_width() * v), 6)

    # -- voice / text turn ---------------------------------------------------------------------------------------
    def toggle_listen(self):
        if self.busy == "listening":
            self.stop_rec.set()
            return
        if self.busy:
            return
        audio.stop_speaking()
        self.busy = "listening"
        self.stop_rec.clear()
        self.mic.config(text="■  Listening… (tap when done)", bg="#dc2626")
        self.set_status("Listening…")
        threading.Thread(target=self._listen_worker, daemon=True).start()

    def _listen_worker(self):
        try:
            wav = audio.record(self.stop_rec, on_level=lambda v: self.q.put(("level", v)))
        except Exception as e:
            self.q.put(("error", f"Microphone problem: {e}"))
            return
        self.q.put(("level", 0))
        if not wav:
            self.q.put(("error", "I didn't hear anything."))
            return
        self.q.put(("thinking", None))
        try:
            r = requests.post(f"{self.api}/api/voice", files={"file": ("utterance.wav", wav, "audio/wav")},
                              data={"session_id": self.session, "language": self.lang}, timeout=120)
            r.raise_for_status()
            self.q.put(("turn", r.json()))
        except requests.RequestException as e:
            self.q.put(("error", f"Backend error: {e}"))

    def send_text(self):
        text = self.entry.get().strip()
        if not text or self.busy:
            return
        self.entry.delete(0, "end")
        self.busy = "thinking"
        self._on_thinking(None)

        def work():
            try:
                r = requests.post(f"{self.api}/api/text", json={"text": text, "session_id": self.session}, timeout=60)
                r.raise_for_status()
                self.q.put(("turn", r.json()))
            except requests.RequestException as e:
                self.q.put(("error", f"Backend error: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _on_thinking(self, _):
        self.busy = "thinking"
        self.mic.config(text="…  Understanding", bg=MUTED)
        self.set_status("Understanding…")

    def _idle(self):
        self.busy = False
        self.mic.config(text="🎤  Speak", bg=TEAL)

    def _on_error(self, text):
        self._idle()
        self.set_status(text)
        self.log(text)

    def _speak(self, native: str, english: str):
        self.reply.config(text=native)
        lang = self.reply_lang if self.reply_lang in ("hi", "te", "kn") else "en"
        api, server_voice = self.api, self.native_voice

        def talk():
            # Windows has no Telugu / Kannada voice (often no Hindi one either): the server speaks those.
            if lang != "en" and server_voice and native != english:
                try:
                    r = requests.post(f"{api}/api/tts", json={"text": native, "lang": lang}, timeout=10)
                    if r.ok and r.content[:4] == b"RIFF" and audio.play_wav(r.content):
                        return
                except requests.RequestException:
                    pass
            audio.speak(native, lang) or audio.speak(english, "en")
        threading.Thread(target=talk, daemon=True).start()

    def _say(self, key: str, **kw):
        native, english = say(key, self.reply_lang, **kw)
        self._speak(native, english)
        self.log(english)

    def _on_turn(self, r: dict):
        self._idle()
        self._clear_actions()
        self.reply_lang = (self.lang if self.lang != "auto" else (r.get("reply_language") or "en")[:2])
        intent, status, slots = r.get("intent"), r.get("status"), r.get("slots") or {}
        asr = r.get("asr") or {}
        self.heard.config(text=f"“{r.get('transcript', '')}”")
        conf = r.get("confidence")
        timing = f" · speech {asr.get('latency_ms')} ms" if asr.get("latency_ms") else ""
        self.meta.config(text=f"{intent} · confidence {round((conf or 0) * 100)}%{timing}\n" + ", ".join(
            f"{k}={v}" for k, v in slots.items() if v not in (None, [], "")))
        self.set_status(status.replace("_", " "))
        self.log(f"heard: {r.get('transcript', '')[:60]}  →  {intent} ({status})")

        if status in ("awaiting_confirmation", "executed") and intent not in ("UNKNOWN", None):
            # The assistant acts in the real app now; the user's final click there is the confirmation.
            requests.post(f"{self.api}/api/session/reset", json={"session_id": self.session}, timeout=5)
            self.session = "desk-" + uuid.uuid4().hex[:8]
            said = " ".join(x for x in (r.get("transcript"), r.get("romanized")) if x)
            self.goal = goal_text(r)
            self.act(planner.plan(intent, slots, self.last_site, said, agent=self.agent_on))
            return
        if self.agent_on and intent in ("UNKNOWN", None) and planner.named_site(r.get("transcript", "")):
            # Not one of our request types, but a website was named: the any-website helper may manage it.
            said = " ".join(x for x in (r.get("transcript"), r.get("romanized")) if x)
            self.goal = said
            self.act(planner.plan("UNKNOWN", {}, self.last_site, said, agent=True))
            return
        # Ask for what's missing / didn't understand: the backend's reply is already in the user's language.
        self._speak(r.get("reply") or "", english_prompt(r))
        if status == "needs_info":
            self.root.after(2600 + 45 * len(r.get("reply") or ""), self.toggle_listen)   # answer hands-free

    # -- doing the task ------------------------------------------------------------------------------------------
    def act(self, task: dict):
        kind = task["kind"]
        if kind == "none":
            return self._say(task.get("say", "not_understood"))
        if kind == "media":
            if self.bridge.send({"type": "media", "action": task["action"]}):
                self.log(f"→ media: {task['action']}")
                return                                   # the extension answers with media_done
            ok = device.media_key(task["action"])
            return self._say("media_" + task["action"] if ok else "device_failed", what=task["action"])
        if kind == "windows":
            if task.get("action") == "device":
                ok, what = device.run(task.get("setting"), task.get("device_action"), task.get("app"))
                self.log(f"→ windows: {what}")
                return self._say("device_done" if ok else "device_failed", what=what)
            return self._offer_reminder(task)
        self.last_site = task["site"] if task["site"] in ("swiggy", "uber") else self.last_site
        task = {**task, "site_name": SITE_NAMES.get(task["site"], task["site"].capitalize()),
                "goal": task.get("goal") or getattr(self, "goal", "")}
        if task.get("note"):
            self._say(task["note"])
        if task.get("simple") and not self.bridge.connected:   # just a page to open: no extension needed
            webbrowser.open(task["url"])
            self.root.after(1500, winctl.raise_chrome)
            self.log(f"→ {task['site']}: {task.get('summary', '')}")
            return self._say("opening", site=task.get("site_name") or task["site"])
        if not self.bridge.connected:
            # Chrome closed (the extension lives in Chrome): start it and send the task once the extension connects.
            if winctl.chrome_path() and winctl.launch_chrome():
                self.pending_task = task
                self.log("Starting Chrome…")
                self.root.after(20000, self._pending_timeout)
                return
            webbrowser.open(task["url"])
            self._need_setup()
            return self._say("no_extension")
        self._send(task)

    def _send(self, task: dict):
        tid = self.bridge.send_task(task)
        if not tid:
            webbrowser.open(task["url"])
            self._need_setup()
            return self._say("no_extension")
        for ms in (700, 2500):                      # bring Chrome in front of other windows
            self.root.after(ms, winctl.raise_chrome)
        self.tasks[tid] = task
        if task.get("continue_id"):
            self.log(f"→ {task['site']}: {task.get('summary', '')}")
            return
        if not task.get("note"):
            self._say("opening", site=task.get("site_name") or task["site"])
        self.log(f"→ {task['site']}: {task.get('summary', '')}")

    def _on_bridge(self, m: dict):
        if m.get("type") == "extension":
            self.ext_dot.config(fg=TEAL if m["connected"] else "#dc2626")
            self.log("Chrome extension connected" if m["connected"] else "Chrome extension disconnected")
            self._setup_status()
            if m["connected"] and self.pending_task:
                task, self.pending_task = self.pending_task, None
                self._send(task)
            return
        if m.get("type") == "hello":
            return
        if m.get("type") == "agent_step":
            return self._agent_step(m)
        if m.get("type") == "media_done":
            n, action = m.get("count", 0), m.get("action", "pause")
            self.log(f"   media {action}: {n} player(s)")
            if n:
                return self._say("media_" + action)
            if action == "pause":
                return self._say("media_none")
            device.media_key(action)                     # nothing found in Chrome tabs: try the media key
            return self._say("media_" + action)
        task = self.tasks.get(m.get("id"), {})
        if m.get("type") == "progress":
            detail = m.get("detail")
            self.log(f"   {m.get('message')}{': ' + str(detail) if detail else ''}")
            return
        if m.get("type") == "done":
            self.tasks.pop(m.get("id"), None)
            msg, detail = m.get("message"), m.get("detail") if isinstance(m.get("detail"), dict) else {}
            self.log(f"   done: {m.get('status')} / {msg}")
            if self._agent_takes_over(m, task):
                return
            if msg == "agent_done":
                return self._say("agent_done", site=task.get("site_name", ""))
            if msg in ("agent_ask", "agent_unavailable"):
                return self._say(msg, site=task.get("site_name", ""), what=m.get("detail") if isinstance(m.get("detail"), str) else "")
            if task.get("note") and msg == "page_open":
                return                       # already explained (Maps route, Amazon search, WhatsApp message)
            if msg == "playing":
                return self._say("playing", what=m.get("detail") if isinstance(m.get("detail"), str) else "")
            if msg == "movie_open":
                return self._say("movie_open", what=detail.get("movie", ""))
            site, name = task.get("site", ""), task.get("site_name") or SITE_NAMES.get(task.get("site", ""), "")
            if site in CHECKED_SITES and m.get("status") in ("ready", "needs_user"):
                self._screen_check(name, msg == "final_step", m.get("focus"))
            if detail.get("missing"):
                self._say("missing_items", site=name, what=", ".join(detail["missing"]))
            if msg == "final_step":
                total = f" ({detail.get('total')})" if detail.get("total") else ""
                if site == "swiggy":
                    return self._say("ready_food", total=total)
                if site == "uber":
                    fare = f" ({detail.get('fare')})" if detail.get("fare") else ""
                    return self._say("ready_ride", option=detail.get("option") or "The ride", fare=fare)
                return self._say("ready_cart", site=name, total=total)
            if msg == "bus_list":
                return self._say("ready_bus", count=detail.get("count", ""), bus=detail.get("bus") or "a bus",
                                 time=detail.get("time", ""), fare=detail.get("fare", ""))
            if msg == "train_list":
                return self._say("ready_train", count=detail.get("count", ""))
            key = DONE_KEYS.get(msg) or ("failed" if m.get("status") == "failed" else "handed_over")
            what = m.get("detail") if isinstance(m.get("detail"), str) else ""
            self._say(key, site=task.get("site_name") or task.get("site", ""), what=what)

    # -- any-website helper ------------------------------------------------------------------------------------------
    def _agent_step(self, m: dict):
        """The extension sent the page; ask the server (Gemini) for the next step and send it back."""
        task = self.tasks.get(m.get("id"), {})
        hist = self.agent_hist.setdefault(m.get("id"), [])

        def work():
            try:
                r = requests.post(f"{self.api}/api/agent/step", timeout=40,
                                  json={"goal": task.get("goal") or task.get("summary", ""), "page": m.get("page") or {},
                                        "history": hist})
                action = r.json() if r.ok else {"error": (r.json().get("detail") if r.headers.get(
                    "content-type", "").startswith("application/json") else r.text)[:200]}
            except (requests.RequestException, ValueError) as e:
                action = {"error": str(e)[:200]}
            if "error" not in action:
                hist.append({k: action.get(k) for k in ("action", "id", "text", "reason") if action.get(k) is not None})
            self.bridge.send({"type": "agent_reply", "req": m.get("req"), "action": action})
        threading.Thread(target=work, daemon=True).start()

    # Site-script outcomes where the any-website helper may still finish the job on the same page.
    HELPER_CAN_TRY = {"no_match", "no_results", "no_rides", "script_error", "unknown_stage", "press_play"}

    def _agent_takes_over(self, m: dict, task: dict) -> bool:
        if not (self.agent_on and task and task.get("action") != "agent" and m.get("message") in self.HELPER_CAN_TRY
                and m.get("status") in ("needs_user", "failed") and task.get("goal")):
            return False
        self.log("   the site script got stuck; the any-website helper is trying on the same page")
        self._send(planner.agent_task(task["goal"], task["site"], task.get("url", ""), continue_id=m.get("id")))
        return True

    def _contacts_dialog(self):
        """Names and WhatsApp numbers for "message amma ..." (stored only on this computer, in settings.json)."""
        win = tk.Toplevel(self.root); win.title("WhatsApp contacts"); win.attributes("-topmost", True)
        tk.Label(win, text="Name as you say it (amma, Ravi) and number with country code (91...)",
                 font=("Segoe UI", 9)).pack(padx=10, pady=(10, 4))
        box = tk.Text(win, width=44, height=8, font=("Consolas", 10))
        box.insert("1.0", "\n".join(f"{k} = {v}" for k, v in planner.CONTACTS.items()) or "amma = 91")
        box.pack(padx=10)

        def save():
            people = {}
            for line in box.get("1.0", "end").splitlines():
                name, _, num = line.partition("=")
                num = "".join(ch for ch in num if ch.isdigit())
                if name.strip() and len(num) >= 10:
                    people[name.strip()] = num
            planner.CONTACTS = people
            save_settings(contacts=people)
            self.log(f"Saved {len(people)} contact(s).")
            win.destroy()
        tk.Button(win, text="Save", command=save, bg=TEAL, fg="white", bd=0, padx=14, pady=4).pack(pady=8)

    # -- Chrome extension set-up -------------------------------------------------------------------------------------
    def _setup_hint(self):
        if not self.bridge.connected:
            self.log("Chrome extension not connected yet. Click \"Set up\" for the steps.")

    def _need_setup(self):
        """A task needed the extension and it isn't connected: show the steps (once per run, unless asked)."""
        self.log("Chrome extension not connected: opened the page only. See the set-up steps.")
        if not self.setup_shown:
            self._setup_dialog()

    def _setup_status(self):
        if not (self.setup_win and self.setup_win.winfo_exists() and self.setup_state):
            return
        if self.bridge.connected:
            self.setup_state.config(text="● Connected. You can close this window and speak.", fg=TEAL)
        else:
            self.setup_state.config(text="● Not connected yet", fg="#dc2626")

    def _setup_dialog(self):
        """Step-by-step help to load the BHASHA extension in Chrome, with buttons for each step."""
        self.setup_shown = True
        if self.setup_win and self.setup_win.winfo_exists():
            self.setup_win.lift()
            return
        folder = setup_help.extension_folder()
        win = self.setup_win = tk.Toplevel(self.root)
        win.title("Set up BHASHA in Chrome")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        tk.Label(win, text="BHASHA clicks and types in websites through its Chrome extension. Add it once:",
                 font=("Segoe UI Semibold", 10), fg=INK, bg=BG, wraplength=440, justify="left").pack(
            anchor="w", padx=14, pady=(12, 6))
        tk.Label(win, text=setup_help.steps_text(), font=("Segoe UI", 10), fg=INK, bg=BG, wraplength=440,
                 justify="left").pack(anchor="w", padx=14)
        tk.Label(win, text="Extension folder", font=("Segoe UI", 9), fg=MUTED, bg=BG).pack(anchor="w", padx=14,
                                                                                         pady=(10, 0))
        path = tk.Entry(win, font=("Consolas", 9), relief="solid", bd=1, width=58)
        path.insert(0, str(folder))
        path.config(state="readonly")
        path.pack(anchor="w", padx=14, fill="x")

        def copy_path():
            self.root.clipboard_clear()
            self.root.clipboard_append(str(folder))
            self.log("Extension folder copied: paste it in Chrome's folder picker.")

        def open_page():
            if not setup_help.open_extensions_page():
                self.log("Chrome not found. Install Google Chrome, then open chrome://extensions.")

        btns = tk.Frame(win, bg=BG)
        btns.pack(anchor="w", padx=14, pady=10)
        for text, cmd, primary in (("Open Chrome extensions", open_page, True),
                                   ("Show the folder", lambda: setup_help.show_folder(folder), False),
                                   ("Copy folder path", copy_path, False)):
            tk.Button(btns, text=text, command=cmd, bd=0, padx=10, pady=5, cursor="hand2",
                      bg=TEAL if primary else "#e2e8f0", fg="white" if primary else INK,
                      font=("Segoe UI Semibold" if primary else "Segoe UI", 9)).pack(side="left", padx=(0, 6))
        self.setup_state = tk.Label(win, text="", font=("Segoe UI Semibold", 10), bg=BG)
        self.setup_state.pack(anchor="w", padx=14)
        tk.Label(win, text="Still red after 30 s? On chrome://extensions, check BHASHA AI is switched on and click its "
                           "reload arrow. Use the Chrome profile that opens when you start Chrome normally.",
                 font=("Segoe UI", 9), fg=MUTED, bg=BG, wraplength=440, justify="left").pack(anchor="w", padx=14,
                                                                                            pady=(4, 12))
        self._setup_status()

    def _pending_timeout(self):
        if self.pending_task:                       # Chrome started but the extension never connected
            task, self.pending_task = self.pending_task, None
            webbrowser.open(task["url"])
            self._need_setup()
            self._say("no_extension")

    def _offer_reminder(self, task: dict):
        at = datetime.fromisoformat(task["at"])
        when = at.strftime("%I:%M %p, %d %b").lstrip("0")
        self.pending_reminder = task
        self._say("reminder_ask", text=task["text"], when=when)
        self._button("Set reminder", self._set_reminder, primary=True)
        self._button("Google Calendar", lambda: webbrowser.open(task["calendar_url"]))
        self._button("Cancel", self._clear_actions)

    def _set_reminder(self):
        task, self.pending_reminder = self.pending_reminder, None
        self._clear_actions()
        if not task:
            return
        res = reminders.schedule(task["text"], datetime.fromisoformat(task["at"]))
        if res["ok"]:
            at = datetime.fromisoformat(task["at"])
            self._say("reminder_set", when=at.strftime("%I:%M %p").lstrip("0"))
            self.log(f"   Windows reminder created: {res['name']}")
        else:
            self.log(f"   reminder failed: {res['error']}")
            self._say("failed")


def main():
    root = tk.Tk()
    app = App(root)
    try:
        root.mainloop()
    finally:
        app.bridge.stop()
        if app.vision:
            app.vision.stop()


if __name__ == "__main__":
    main()
