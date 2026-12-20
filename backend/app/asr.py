"""Speech-to-text: ffmpeg noise cleanup + a pluggable recogniser.

Providers (ASR_PROVIDER in .env, or passed explicitly by eval/eval.py):
  whisper       our LoRA fine-tuned Whisper (training/finetune_whisper_lora.ipynb), run locally on
                CPU with faster-whisper / CTranslate2 int8. Model dir from WHISPER_MODEL.
  whisper-base  stock multilingual Whisper-small: the "before fine-tuning" baseline.
  sarvam        Sarvam AI saaras:v4 cloud API: the commercial baseline.

Pipeline for every clip:
  1. ffmpeg  -> 16 kHz mono WAV, band-pass to the speech range and loudness
                normalisation (an FFT denoiser was tested and dropped). Rumble below and hiss
                above the speech range are cut before ASR sees the audio.
  2. Sarvam  -> POST https://api.sarvam.ai/speech-to-text  (mode=codemix keeps
                English words in Latin script and Indic words in native script,
                which is what code-mixed speech looks like when written).
"""
import asyncio
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import httpx

SARVAM_URL = "https://api.sarvam.ai/speech-to-text"

# Words that often get mis-heard in noise. Sarvam's `keyterms` biases the
# recogniser towards them (max 50 terms).
KEYTERMS = [
    "Majestic", "Kempegowda", "Whitefield", "Electronic City", "Koramangala",
    "Indiranagar", "Jayanagar", "Silk Board", "Hebbal", "Yeshwanthpur",
    "Marathahalli", "MG Road", "KR Puram", "Banashankari", "Namma Metro",
    "BMTC", "Hyderabad", "Secunderabad", "Gachibowli", "Ameerpet",
    "Connaught Place", "Noida", "Gurgaon", "Andheri", "Dadar",
    "ticket", "metro", "bus", "auto", "cab", "biryani", "dosa", "idli",
    "Swiggy", "Zomato", "Rapido", "Ola", "Uber",
]


def _ffmpeg() -> str | None:
    return os.getenv("FFMPEG_PATH") or shutil.which("ffmpeg")


def preprocess(audio_path: Path) -> tuple[Path, dict]:
    """Return a cleaned 16 kHz mono WAV (or the original file if ffmpeg is missing)."""
    exe = _ffmpeg()
    if not exe or os.getenv("DENOISE", "true").lower() != "true":
        return audio_path, {"denoised": False, "reason": "ffmpeg not found" if not exe else "disabled"}
    out = audio_path.with_name(audio_path.stem + "_clean.wav")
    # Band-pass to the speech range and even out the loudness. The FFT denoiser (afftdn) was dropped: on our recorded
    # clips mixed with real bus/metro/station/cafe noise (DEMAND) it lost 2 of 28 quiet clips and did no better in
    # noise on average (eval/tune_asr.py, Dec 2026). Override with DENOISE_FILTERS.
    filters = os.getenv("DENOISE_FILTERS", "highpass=f=120,lowpass=f=7000,dynaudnorm=f=150:g=15")
    cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-i", str(audio_path),
           "-af", filters, "-ac", "1", "-ar", "16000", str(out)]
    try:
        subprocess.run(cmd, check=True, timeout=30, capture_output=True)
        return out, {"denoised": True, "filters": filters}
    except (subprocess.SubprocessError, OSError) as exc:
        return audio_path, {"denoised": False, "reason": f"ffmpeg failed: {exc}"}


BACKEND_DIR = Path(__file__).resolve().parent.parent
_whisper_models: dict = {}


def _whisper_prompt() -> str:
    # Whisper's prompt biases spelling and script: show it code-mixed text with English in Latin script.
    return ("Majestic inda Whitefield ge metro ticket book maadi. Connaught Place se Noida auto book karo. "
            "Order 2 masala dosa. " + ", ".join(KEYTERMS[:25]) + ".")


def whisper_model_name(provider: str) -> str:
    if provider == "whisper-base":
        return os.getenv("WHISPER_BASE_MODEL", "small")
    name = os.getenv("WHISPER_MODEL", "small")
    local = (BACKEND_DIR / name)
    return str(local) if local.exists() else name   # a local dir, or a faster-whisper size / HF repo id


LANG_NAMES = {"kn": "kannada", "te": "telugu", "hi": "hindi"}
SUPPORTED = ("kn", "te", "hi", "en")


def model_for(lang: str) -> str:
    """Our fine-tuned model if present, else the published language-adapted one, else stock Whisper."""
    if lang in LANG_NAMES:
        for cand in (os.getenv(f"WHISPER_MODEL_{lang.upper()}", ""), f"models/voxnova-whisper-{lang}-ct2",
                     f"models/whisper-{LANG_NAMES[lang]}-small-ct2"):
            if cand and (BACKEND_DIR / cand).is_dir():
                return str(BACKEND_DIR / cand)
    return os.getenv("WHISPER_EN_MODEL", "small")          # English (and the fallback): stock multilingual Whisper


def detect_language(audio, fallback: str | None = None) -> tuple[str, float]:
    """Spoken-language guess among kn/te/hi/en with a small stock Whisper. Kannada is often missed by
    Whisper's detector, so an unsure guess defers to the conversation's language (fallback)."""
    model = _load_whisper(os.getenv("WHISPER_LID_MODEL", "small"))   # "base" took Telugu for Hindi in testing
    _, _, probs = model.detect_language(audio)
    ours = {l: p for l, p in probs if l in SUPPORTED}
    total = sum(ours.values()) or 1.0
    best = max(ours, key=ours.get) if ours else (fallback or "en")
    conf = ours.get(best, 0.0) / total
    if fallback and conf < 0.6:
        return fallback, conf
    return best, conf


def _load_whisper(name: str):
    if name not in _whisper_models:
        from faster_whisper import WhisperModel  # imported lazily: heavy, and unused with Sarvam
        _whisper_models[name] = WhisperModel(name, device="cpu", compute_type="int8",
                                             cpu_threads=int(os.getenv("WHISPER_THREADS", "0")) or 0)
    return _whisper_models[name]


def _read_wav_16k(path: Path):
    """Our ffmpeg step always writes 16 kHz mono PCM WAV; read it with numpy so we don't
    depend on PyAV (whose newer releases break faster-whisper's own decoder)."""
    import wave
    import numpy as np
    if path.suffix.lower() == ".wav":
        with wave.open(str(path), "rb") as w:
            if w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2:
                return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return str(path)  # anything else: let faster-whisper decode it


def _run(name: str, audio, lang: str | None):
    model = _load_whisper(name)
    segments, info = model.transcribe(
        audio, language=lang, task="transcribe", beam_size=int(os.getenv("WHISPER_BEAM_SIZE", "1")), vad_filter=True,
        condition_on_previous_text=False, temperature=0.0, without_timestamps=True)
    return [s for s in segments if s.no_speech_prob < 0.7], info


def _whisper_transcribe(path: Path, provider: str, language: str | None = None,
                        session_lang: str | None = None) -> dict:
    audio = _read_wav_16k(path)
    lid_conf = None
    if provider == "whisper-base":                       # stock baseline for the evaluation table
        name, lang = whisper_model_name(provider), os.getenv("WHISPER_LANGUAGE", "kn") or None
    else:
        lang = language if language in SUPPORTED else None
        if lang is None:
            lang, lid_conf = detect_language(audio, session_lang)
        name = model_for(lang)
    source = "chosen" if language in SUPPORTED else "detected"
    if (source == "detected" and provider != "whisper-base" and lang != "kn"
            and os.getenv("KANNADA_WORD_CHECK", "true").lower() == "true"):
        # The detector takes most Kannada for Hindi/English. Second opinion from the words: transcribe with the
        # Kannada model and keep it if the result reads as Kannada (Hindi speech keeps "se/ke/karo" and stays Hindi).
        kn_segs, kn_info = _run(model_for("kn"), audio, "kn")
        from app import lexicon
        kn_text = " ".join(s.text.strip() for s in kn_segs).strip()
        if kn_text and lexicon.sounds_kannada(lexicon.fix_roman([lexicon.romanize(w) for w in lexicon.clean_words(kn_text)])):
            lang, name, source = "kn", model_for("kn"), "detected (Kannada words)"
            segs, info = kn_segs, kn_info
        elif lang in ("hi", "en") and os.getenv("TELUGU_WORD_CHECK", "true").lower() == "true":
            # The detector also takes Telugu for Hindi ("masala dosa order cheyi" came back in Devanagari). Same
            # second opinion with the Telugu model: keep it if the words read as Telugu.
            te_segs, te_info = _run(model_for("te"), audio, "te")
            te_text = " ".join(s.text.strip() for s in te_segs).strip()
            if te_text and lexicon.sounds_telugu(lexicon.fix_roman([lexicon.romanize(w) for w in lexicon.clean_words(te_text)])):
                lang, name, source = "te", model_for("te"), "detected (Telugu words)"
                segs, info = te_segs, te_info
        if not source.endswith("words)"):         # neither check took it: transcribe in the detected language
            segs, info = _run(name, audio, lang)
    else:
        segs, info = _run(name, audio, lang)
    text = " ".join(s.text.strip() for s in segs).strip()
    dur = sum(max(s.end - s.start, 0.01) for s in segs)
    import math
    conf = (math.exp(sum(s.avg_logprob * max(s.end - s.start, 0.01) for s in segs) / dur) if segs else 0.0)
    return {"text": text, "language_code": f"{lang}-IN" if lang else info.language,
            "language_source": source,
            "language_probability": lid_conf, "asr_confidence": round(min(1.0, conf), 3), "model": Path(name).name,
            "audio_s": round(len(audio) / 16000, 1)}


async def transcribe_audio(audio_path: Path, provider: str | None = None, language: str | None = None,
                           session_lang: str | None = None) -> dict:
    provider = (provider or os.getenv("ASR_PROVIDER", "whisper")).lower()
    if provider in ("whisper", "whisper-base"):
        started = time.perf_counter()                    # includes conversion + denoising
        clean_path, prep = preprocess(audio_path)
        try:
            r = await asyncio.to_thread(_whisper_transcribe, clean_path, provider, language, session_lang)
        finally:
            if clean_path != audio_path:
                clean_path.unlink(missing_ok=True)
        mname = r["model"]
        label = ("VOXNOVA fine-tuned" if mname.startswith("voxnova") else
                 "Whisper language-adapted" if mname.startswith("whisper-") else "Whisper stock")
        return {**r, "provider": f"{label} ({r.pop('model')}, local CPU)",
                "latency_ms": round((time.perf_counter() - started) * 1000), "preprocessing": prep, "is_demo": False}
    try:
        return await _sarvam_transcribe(audio_path)
    except Exception as e:
        # No internet, credits or key: fall back to the local Whisper model rather than failing the request.
        fallback = os.getenv("ASR_FALLBACK", "whisper").lower()
        if fallback not in ("whisper", "whisper-base"):
            raise
        r = await transcribe_audio(audio_path, fallback)
        return {**r, "fallback_from": "sarvam", "fallback_reason": str(e)[:200]}


async def _sarvam_transcribe(audio_path: Path) -> dict:
    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY is not set in backend/.env "
                           "(or set ASR_PROVIDER=whisper to use the local Whisper model)")

    clean_path, prep = preprocess(audio_path)
    started = time.perf_counter()
    data = {
        "model": os.getenv("SARVAM_MODEL", "saaras:v4"),
        "mode": os.getenv("SARVAM_MODE", "codemix"),
        "language_code": os.getenv("SARVAM_LANGUAGE", "unknown"),
        "keyterms": json.dumps(KEYTERMS[:50]),
    }
    try:
        with open(clean_path, "rb") as fh:
            files = {"file": (clean_path.name, fh, "audio/wav" if clean_path.suffix == ".wav" else "application/octet-stream")}
            async with httpx.AsyncClient(timeout=60) as client:
                resp = await client.post(SARVAM_URL, headers={"api-subscription-key": api_key},
                                         data=data, files=files)
    finally:
        if clean_path != audio_path:
            clean_path.unlink(missing_ok=True)

    if resp.status_code != 200:
        try:
            msg = resp.json().get("error", {}).get("message", resp.text)
        except ValueError:
            msg = resp.text
        raise RuntimeError(f"Sarvam STT error {resp.status_code}: {msg}")

    body = resp.json()
    return {
        "text": (body.get("transcript") or "").strip(),
        "language_code": body.get("language_code"),
        # Only confidence-like signal Sarvam returns; None when language was forced.
        "language_probability": body.get("language_probability"),
        "provider": f"SARVAM {data['model']} ({data['mode']})",
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "preprocessing": prep,
        "is_demo": False,
    }
