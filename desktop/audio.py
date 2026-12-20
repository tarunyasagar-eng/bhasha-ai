"""Microphone recording and spoken replies for the desktop assistant."""
from __future__ import annotations

import io
import subprocess
import threading
import wave

import numpy as np

RATE = 16000
FRAME = 1280          # 80 ms at 16 kHz, same step as the web app


class EndOfSpeech:
    """Decides when the speaker has finished: 0.9 s below a threshold that follows the background noise (slowly
    tracked floor) and the speaker's own loudness (a fraction of their peak). Same rule as the web app, so noise
    that rises after the mic opens does not keep the recording going until the time limit."""

    def __init__(self, max_s: float = 10.0, silence_s: float = 0.9, give_up_s: float = 6.0):
        self.max_ms, self.silence_ms, self.give_up_ms = max_s * 1000, silence_s * 1000, give_up_s * 1000
        self.t = 0.0
        self.floor = None
        self.peak = 0.0
        self.voiced = 0.0
        self.spoke = False
        self.last_voice = 0.0

    def push(self, rms: float, step_ms: float = 80.0) -> bool:
        """Feed one frame's loudness; returns True when recording should stop."""
        self.t += step_ms
        if self.t < 300:                       # skip the key press / mic-open click
            return False
        self.floor = rms if self.floor is None else (
            self.floor * 0.7 + rms * 0.3 if rms < self.floor else self.floor * 0.995 + rms * 0.005)
        thresh = max(0.01, self.floor * 2.0, self.peak * 0.22)
        if rms > thresh:
            self.voiced += step_ms
            self.last_voice = self.t
            self.peak = max(self.peak, rms)
            if self.voiced > 160:
                self.spoke = True
        silent = self.t - self.last_voice
        return self.t > self.max_ms or (self.spoke and silent > self.silence_ms) or (
            not self.spoke and self.t > self.give_up_ms)


def record(stop: threading.Event, on_level=None, max_s: float = 10.0) -> bytes | None:
    """Record from the default microphone until the speaker stops (or `stop` is set). Returns WAV bytes, or None
    if nobody spoke."""
    import sounddevice as sd

    detector, chunks = EndOfSpeech(max_s=max_s), []
    with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=FRAME) as stream:
        while not stop.is_set():
            block, _ = stream.read(FRAME)
            chunks.append(block[:, 0].copy())
            rms = float(np.sqrt(np.mean(block ** 2)))
            if on_level:
                on_level(min(1.0, rms * 12))
            if detector.push(rms):
                break
    if not detector.spoke and not stop.is_set():
        return None
    pcm = (np.clip(np.concatenate(chunks), -1, 1) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


# -- spoken replies (Windows' built-in speech, no internet) ---------------------------------------------------------
_PS_SPEAK = r"""
[Console]::InputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like ($env:BHASHA_LANG + '*') } | Select-Object -First 1
if ($v) { $s.SelectVoice($v.VoiceInfo.Name) } elseif ($env:BHASHA_LANG -ne 'en') { exit 3 }
$s.Rate = 1
$s.Speak([Console]::In.ReadToEnd())
"""
_speaker: subprocess.Popen | None = None


def speak(text: str, lang: str = "en") -> bool:
    """Speak `text` with a Windows voice for `lang` ('en', 'hi', 'te', 'kn'). Returns False if there is no voice
    for that language (the caller then speaks the English version). Text goes through stdin, never the command line."""
    global _speaker
    stop_speaking()
    import os
    env = {**os.environ, "BHASHA_LANG": lang}
    _speaker = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_SPEAK],
                                stdin=subprocess.PIPE, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    _speaker.stdin.write(text.encode("utf-8"))
    _speaker.stdin.close()
    if lang != "en":
        try:
            return _speaker.wait(timeout=1.5) != 3
        except subprocess.TimeoutExpired:
            return True                # still speaking: a voice was found
    return True


def play_wav(data: bytes) -> bool:
    """Play WAV audio (the server's Telugu / Kannada / Hindi voice) without blocking."""
    import os
    import tempfile
    import winsound
    stop_speaking()
    path = os.path.join(tempfile.gettempdir(), "bhasha_reply.wav")
    try:
        with open(path, "wb") as f:
            f.write(data)
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
        return True
    except (OSError, RuntimeError):
        return False


def stop_speaking():
    if _speaker and _speaker.poll() is None:
        _speaker.kill()
    try:
        import winsound
        winsound.PlaySound(None, 0)
    except (ImportError, RuntimeError):
        pass
