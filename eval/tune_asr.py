"""Compare speech-recognition settings on the recorded test clips, clean and with added noise.

    python eval/tune_asr.py --clips eval/data/collected            # on this computer
    python /app/eval/tune_asr.py --clips /data/collected            # inside the server container

For every clip and every noise condition, each setting transcribes the audio (language from the clip's label, so
this measures recognition, not language detection), then the understanding model runs on the transcript. Reported per
setting and noise: intent accuracy, place/item slot accuracy, character error rate (on romanised text) and seconds.
A setting is only worth shipping if it is better on intent + slots without being worse clean.

Noise is mixed in at a fixed signal-to-noise ratio:
  babble  = three *other* recorded clips summed (people talking nearby: bus stand, canteen)
  traffic = low-frequency rumble (brown noise) with random horn-like tones
"""
from __future__ import annotations

import argparse
import os
import json
import random
import sys
import time
import unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "backend", Path("/app/backend")):
    if p.exists():
        sys.path.insert(0, str(p))
from app import asr, lexicon, nlu_local  # noqa: E402

LANG = {"kn-en": "kn", "te-en": "te", "hi-en": "hi", "en": "en"}
# Words the speech model should expect: places, apps and command words, in the Roman code-mixed style people type.
VOCAB = {
    "kn": "Majestic, Whitefield, Koramangala, Indiranagar, Banashankari, Jayanagar, Electronic City, Silk Board, "
          "Hebbal, Yeshwanthpur, metro, ticket, auto, cab, bike, Uber, Swiggy, Zomato, Blinkit, Zepto, masala dosa, "
          "book maadi, order maadi, cancel maadi, remind maadi, inda, ge, naale, indu",
    "te": "Charminar, Kukatpally, Hitech City, Ameerpet, Secunderabad, Shamshabad, Gachibowli, Madhapur, Dilsukhnagar, "
          "Miyapur, LB Nagar, metro, ticket, auto, cab, bike, Uber, Swiggy, Zomato, Blinkit, Zepto, biryani, "
          "book cheyyi, order cheyyi, cancel cheyyi, gurthu cheyyi, nunchi, ki, repu, ivala",
    "hi": "Connaught Place, Andheri, Bandra, Dadar, Noida, Gurgaon, Saket, Karol Bagh, Dwarka, Powai, metro, ticket, "
          "auto, cab, bike, Uber, Swiggy, Zomato, Blinkit, Zepto, paneer, book karo, order karo, cancel karo, "
          "yaad dilana, se, tak, kal, aaj",
}
SETTINGS = {
    "current (beam 1)": dict(beam_size=1),
    # What the live server really does: the ffmpeg filter chain in app/asr.py, then beam 1.
    "server: ffmpeg filter": dict(beam_size=1, ffmpeg="highpass=f=120,lowpass=f=7000,afftdn=nf=-25:tn=1,dynaudnorm=f=150:g=15"),
    "band-pass + loudness only": dict(beam_size=1, ffmpeg="highpass=f=120,lowpass=f=7000,dynaudnorm=f=150:g=15"),
    "gentler denoise": dict(beam_size=1, ffmpeg="highpass=f=100,lowpass=f=7500,afftdn=nf=-30:nr=8:tn=1,dynaudnorm=f=150:g=15"),
    "beam 5": dict(beam_size=5),
    "beam 5 + vocab prompt": dict(beam_size=5, prompt=True),
    "beam 5 + hotwords": dict(beam_size=5, hotwords=True),
    "beam 5, no VAD": dict(beam_size=5, vad=False),
    # For comparison only: the recognition setup of github.com/mr-bharath-206/whisper (stock Whisper small, automatic
    # language, its word-list prompt, beam 5, its VAD settings and spectral noise gate), and our models + that gate.
    "friend: stock small + gate": dict(beam_size=5, model="small", auto=True, prompt_text=(
        "నమస్తే, open Chrome, open Gmail, search YouTube, play song, pause, full screen, next video, "
        "Hyderabad weather, Telugu మరియు English mixed commands."), denoise=True, friend_vad=True),
    "ours + friend's noise gate": dict(beam_size=1, denoise=True),
}


def friend_reduce_noise(audio: np.ndarray, strength: float = 0.72) -> np.ndarray:
    """Spectral gate from github.com/mr-bharath-206/whisper (whisper_telugu/audio.py), reproduced to compare."""
    from scipy import ndimage, signal
    sr = 16000
    if len(audio) < 512:
        return audio.copy()
    sos = signal.butter(4, [85.0 / (sr / 2), 7600.0 / (sr / 2)], btype="bandpass", output="sos")
    filtered = signal.sosfiltfilt(sos, audio).astype(np.float32)
    _, _, spec = signal.stft(filtered, fs=sr, nperseg=512, noverlap=384)
    power = np.abs(spec) ** 2
    energy = power.mean(axis=0)
    quiet = energy <= np.quantile(energy, 0.20)
    noise = power[:, quiet].mean(axis=1, keepdims=True)
    gain = ndimage.uniform_filter(np.maximum(0.14, 1 - strength * noise / (power + 1e-10)), size=(3, 3), mode="nearest")
    _, cleaned = signal.istft(spec * gain, fs=sr, nperseg=512, noverlap=384)
    out = cleaned[:len(audio)].astype(np.float32)
    peak = float(np.max(np.abs(out))) or 1.0
    gain = min(6.0, 0.85 / peak)
    return np.clip(out * gain, -1, 1).astype(np.float32) if gain > 1.05 else out


def load_clips(folder: Path) -> list[dict]:
    out = []
    for p in sorted((folder / "labels").glob("*.json")):
        lab = json.loads(p.read_text(encoding="utf-8"))
        wav = folder / lab["audio"]
        if wav.exists() and lab.get("intent") not in (None, "", "UNKNOWN"):
            lab["wav"] = asr._read_wav_16k(wav)
            if isinstance(lab["wav"], str):
                continue
            out.append(lab)
    return out


def mix(speech: np.ndarray, noise: np.ndarray, snr_db: float) -> np.ndarray:
    noise = np.resize(noise, speech.shape)
    ps, pn = np.mean(speech ** 2) + 1e-9, np.mean(noise ** 2) + 1e-9
    out = speech + noise * np.sqrt(ps / (pn * 10 ** (snr_db / 10)))
    return (out / max(1.0, np.abs(out).max())).astype(np.float32)


def babble(clips: list[dict], i: int, n: int, rng: random.Random) -> np.ndarray:
    others = [c["wav"] for j, c in enumerate(clips) if j != i and c["card_id"] != clips[i]["card_id"]]
    total = np.zeros(n, np.float32)
    for w in rng.sample(others, min(3, len(others))):
        start = rng.randrange(max(1, len(w) - n)) if len(w) > n else 0
        total += np.resize(w[start:start + n], n)
    return total


def traffic(n: int, rng: random.Random) -> np.ndarray:
    white = np.random.default_rng(rng.randrange(1 << 30)).standard_normal(n).astype(np.float32)
    brown = np.cumsum(white); brown -= np.convolve(brown, np.ones(4000) / 4000, mode="same")   # rumble, no drift
    t = np.arange(n) / 16000
    for _ in range(2):                                                                          # two short horns
        s = rng.uniform(0, max(0.1, t[-1] - 0.6)); f = rng.uniform(380, 520)
        brown += (np.sin(2 * np.pi * f * t) * ((t > s) & (t < s + 0.5)) * np.abs(brown).max() * 0.6).astype(np.float32)
    return brown.astype(np.float32)


def roman(text: str) -> str:
    words = lexicon.clean_words(text)
    return " ".join(lexicon.romanize(w).lower() for w in words)


def cer(ref: str, hyp: str) -> tuple[int, int]:
    r, h = ref.replace(" ", ""), hyp.replace(" ", "")
    d = list(range(len(h) + 1))
    for i, rc in enumerate(r, 1):
        prev, d[0] = d[0], i
        for j, hc in enumerate(h, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (rc != hc))
    return d[len(h)], max(1, len(r))


def slots_ok(want: dict, got: dict) -> tuple[int, int]:
    """Places, vehicle, mode and item names (dates are excluded: the recording date differs from the label's)."""
    hit = total = 0
    for k in ("from_location", "to_location", "vehicle_type", "transit_mode"):
        if want.get(k):
            total += 1
            hit += (got.get(k) or "").lower() == str(want[k]).lower()
    for item in want.get("items") or []:
        total += 1
        hit += any(lexicon.norm_item(item["name"]) == lexicon.norm_item(g["name"]) for g in got.get("items") or []) \
            if hasattr(lexicon, "norm_item") else any(item["name"].lower() in g["name"].lower() or
                                                      g["name"].lower() in item["name"].lower() for g in got.get("items") or [])
    return hit, total


def ffmpeg_filter(audio: np.ndarray, filters: str) -> np.ndarray:
    """Run float32 16 kHz audio through an ffmpeg filter chain via pipes (same filters as the server)."""
    import shutil, subprocess
    exe = os.getenv("FFMPEG_PATH") or shutil.which("ffmpeg")
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes()
    out = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "pipe:0",
                          "-af", filters, "-f", "s16le", "-ar", "16000", "-ac", "1", "pipe:1"],
                         input=pcm, capture_output=True, check=True, timeout=60).stdout
    return np.frombuffer(out, np.int16).astype(np.float32) / 32768


def run(model_name: str, audio: np.ndarray, lang: str, s: dict) -> str:
    model = asr._load_whisper(s.get("model", model_name))
    if s.get("denoise"):
        audio = friend_reduce_noise(audio)
    if s.get("ffmpeg"):
        audio = ffmpeg_filter(audio, s["ffmpeg"])
    kw = dict(language=None if s.get("auto") else lang, task="transcribe", beam_size=s.get("beam_size", 1),
              vad_filter=s.get("vad", True), condition_on_previous_text=False, temperature=0.0, without_timestamps=True)
    if s.get("prompt_text"):
        kw["initial_prompt"] = s["prompt_text"]
    if s.get("friend_vad"):
        kw.update(vad_parameters={"threshold": 0.45, "min_silence_duration_ms": 450, "speech_pad_ms": 250},
                  no_speech_threshold=0.65, temperature=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
    if s.get("prompt"):
        kw["initial_prompt"] = VOCAB.get(lang)
    if s.get("hotwords"):
        kw["hotwords"] = VOCAB.get(lang)
    segs, _ = model.transcribe(audio, **kw)
    return " ".join(x.text.strip() for x in segs if x.no_speech_prob < 0.7).strip()


NOISE_DIR = Path(__file__).parent / "data" / "noise" / "demand"
_demand: dict = {}


def demand(name: str, n: int, rng: random.Random) -> np.ndarray:
    """A random stretch of a real DEMAND recording (bus, metro, station, street ...), CC BY-SA 3.0."""
    if name not in _demand:
        import wave
        with wave.open(str(NOISE_DIR / f"{name}.wav")) as f:       # 16 kHz, 16-bit mono (one microphone)
            assert f.getframerate() == 16000 and f.getsampwidth() == 2, "use the 16k DEMAND files"
            _demand[name] = np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32) / 32768
    w = _demand[name]
    start = rng.randrange(max(1, len(w) - n))
    return np.resize(w[start:start + n], n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", required=True)
    ap.add_argument("--settings", default=",".join(SETTINGS))
    ap.add_argument("--noise", default="clean,babble 5dB,babble 0dB,traffic 5dB")
    ap.add_argument("--out", default="tune_asr_results.json")
    a = ap.parse_args()
    clips = load_clips(Path(a.clips))
    rng = random.Random(7)
    conds = a.noise.split(",")
    print(f"{len(clips)} clips; settings: {a.settings}; noise: {conds}", flush=True)
    noisy = {}
    for i, c in enumerate(clips):
        n = len(c["wav"])
        for cond in conds:
            kind, _, db = cond.partition(" ")
            if kind == "clean":
                noisy[(i, cond)] = c["wav"]
            else:
                src = (babble(clips, i, n, rng) if kind == "babble" else traffic(n, rng) if kind == "traffic"
                       else demand(kind, n, rng))
                noisy[(i, cond)] = mix(c["wav"], src, float(db.replace("dB", "")))
    now = datetime(2026, 12, 19, 12, 0)
    table = defaultdict(lambda: defaultdict(float))
    rows = []
    for name in a.settings.split(","):
        s = SETTINGS[name]
        for cond in conds:
            agg = table[(name, cond)]
            for i, c in enumerate(clips):
                lang = LANG.get(c["language_mix"], "en")
                t0 = time.time()
                hyp = run(asr.model_for(lang), noisy[(i, cond)], lang, s)
                agg["secs"] += time.time() - t0
                try:
                    f = nlu_local.understand(hyp, None, now, lang) if hyp else {"intent": "UNKNOWN", "slots": {}}
                except ValueError:
                    f = {"intent": "UNKNOWN", "slots": {}}
                want = json.loads(c.get("slots_json") or "{}")
                h, t = slots_ok(want, f.get("slots") or {})
                e, nref = cer(roman(c["ref_transcript"]), roman(hyp))
                agg["n"] += 1; agg["intent"] += f["intent"] == c["intent"]; agg["slot_hit"] += h; agg["slot_tot"] += t
                agg["cer_e"] += e; agg["cer_n"] += nref
                rows.append({"setting": name, "noise": cond, "card": c["card_id"], "ref": c["ref_transcript"], "hyp": hyp,
                             "intent": f["intent"], "want_intent": c["intent"], "slots": f.get("slots"), "want": want})
            print(f"{name:24} {cond:11} intent {agg['intent'] / agg['n']:.0%}  slots {agg['slot_hit'] / max(1, agg['slot_tot']):.0%}"
                  f"  CER {agg['cer_e'] / agg['cer_n']:.1%}  {agg['secs'] / agg['n']:.1f} s/clip", flush=True)
    Path(a.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
