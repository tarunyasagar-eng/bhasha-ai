"""Evaluate the speech-to-intent pipeline on the custom-recorded local test set.

Usage (from the backend folder, with the venv active):
    python ../eval/eval.py                      # full pipeline: audio -> Sarvam -> Claude
    python ../eval/eval.py --limit 20           # quick smoke run
    python ../eval/eval.py --oracle             # also run NLU on the reference transcripts,
                                                # to separate ASR errors from NLU errors
    python ../eval/eval.py --asr whisper-base,whisper,sarvam
                                                # compare recognisers on the same clips

Reads eval/data/manifest.csv (written by the app's "Test Set" page):
    audio, ref_transcript, intent, slots_json, noise, speaker, language_mix, environment

Writes eval/results/<timestamp>/{predictions.jsonl, report.md, metrics.json}.

Metrics
  ASR : WER, CER (case/punctuation-normalised), total audio duration
  NLU : intent accuracy + macro-F1, slot precision/recall/F1, exact-frame accuracy
  Conf: ECE (10 bins), reliability table, accuracy/coverage at the LOW_CONFIDENCE threshold
  Ops : end-to-end latency p50 / p90
  Every metric is also broken down by noise level and language mix.
"""
import argparse
import asyncio
import csv
import json
import os
import re
import subprocess
import shutil
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT.parent / "backend"
sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND / ".env")

from app import nlu  # noqa: E402
from app.asr import transcribe_audio  # noqa: E402
from app import lexicon  # noqa: E402
from app.main import _combined_confidence, LOW_CONFIDENCE  # noqa: E402


# ------------------------------------------------------------------ text utils

def norm_text(s: str) -> list[str]:
    s = unicodedata.normalize("NFC", s or "").lower()
    # Drop punctuation/symbols by Unicode category. (A regex like [^\w\s] would also strip
    # Indic vowel signs and viramas, which are combining marks, and split ಟಿಕೆಟ್ into fragments.)
    s = "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in s)
    # Recognisers write native script while references may be typed in Roman letters (or the other way round):
    # compare both in the same everyday Roman spelling, with doubled letters collapsed ("cheyyandi" = "cheyandi").
    return [re.sub(r"(.)\1+", r"\1", lexicon.romanize(w).lower()) for w in s.split()]


def edit_distance(a, b) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def norm_val(v):
    if isinstance(v, list):
        return sorted((norm_val(i.get("name")), int(i.get("quantity") or 1)) for i in v)
    if isinstance(v, str):
        if re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", v):
            return v[:16]                     # compare datetimes to the minute
        return " ".join(norm_text(v))
    return v


FREE_TEXT = {"reminder_text"}


def slot_scores(gold: dict, pred: dict) -> tuple[int, int, int]:
    """Return (true positives, predicted non-empty, gold non-empty)."""
    # reminder_text is free wording ("call amma" / "amma ge call maadu"): reminders are judged by intent + time
    filled = lambda d: {k: norm_val(v) for k, v in (d or {}).items() if v not in (None, "", []) and k not in FREE_TEXT}
    g, p = filled(gold), filled(pred)
    tp = sum(1 for k, v in g.items() if k in p and p[k] == v)
    return tp, len(p), len(g)


def duration_s(path: Path) -> float:
    exe = os.getenv("FFMPEG_PATH") or shutil.which("ffmpeg")
    probe = exe and Path(exe).with_name("ffprobe" + Path(exe).suffix)
    if not probe or not probe.exists():
        return 0.0
    out = subprocess.run([str(probe), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


AUTO_LANG = False

# ------------------------------------------------------------------ run

def _recorded_at(row):
    try:
        return datetime.fromisoformat(row["recorded_at"]) if row.get("recorded_at") else None
    except ValueError:
        return None


def load_rows(manifest: Path) -> list[dict]:
    """Clips from the Test Set page (manifest.csv) plus clips recorded on phones (collected/labels/*.json)."""
    rows = []
    if manifest.exists():
        with open(manifest, encoding="utf-8") as fh:
            rows += [{**r, "_dir": str(manifest.parent)} for r in csv.DictReader(fh)]
    collected = manifest.parent / "collected"
    for p in sorted((collected / "labels").glob("*.json")) if (collected / "labels").is_dir() else []:
        rows.append({**json.loads(p.read_text(encoding="utf-8")), "_dir": str(collected)})
    return rows


async def run_one(row, sem, oracle, provider, data_dir):
    async with sem:
        data_dir = Path(row.pop("_dir", data_dir))
        audio = data_dir / row["audio"]
        when = _recorded_at(row)      # "tomorrow 9" means tomorrow from the day it was recorded
        rec = {**row, "gold_slots": json.loads(row.get("slots_json") or "{}"), "duration_s": duration_s(audio)}
        t0 = time.perf_counter()
        try:
            # The app lets the user pick the language, so the evaluation does too (from the clip's language_mix
            # label, e.g. "te-en" -> te). Pass --auto-language to measure the automatic guess instead.
            lang = None if AUTO_LANG else (row.get("language_mix") or "")[:2].lower() or None
            asr = await transcribe_audio(audio, provider, language=lang)
            frame = await nlu.understand(asr["text"], None, asr.get("language_code"), now=when)
            rec["hyp_transcript"] = asr["text"]
            rec["asr_language_probability"] = asr.get("language_probability")
            rec["pred_intent"], rec["pred_slots"] = frame["intent"], frame["slots"]
            rec["confidence"], _ = _combined_confidence(frame["confidence"], asr)
            rec["nlu_fallback"] = bool(frame.get("nlu_error"))
        except Exception as exc:  # keep going; count as a failure
            rec.update(hyp_transcript="", pred_intent="ERROR", pred_slots={}, confidence=0.0, error=str(exc))
        rec["latency_ms"] = round((time.perf_counter() - t0) * 1000)
        if oracle:
            f = await nlu.understand(row["ref_transcript"], None, None, now=when)
            rec["oracle_intent"], rec["oracle_slots"] = f["intent"], f["slots"]
        return rec


def metrics(recs, prefix="") -> dict:
    if not recs:
        return {}
    words = [(norm_text(r["ref_transcript"]), norm_text(r["hyp_transcript"])) for r in recs]
    w_err = sum(edit_distance(a, b) for a, b in words); w_tot = sum(len(a) for a, _ in words) or 1
    chars = [("".join(a), "".join(b)) for a, b in words]
    c_err = sum(edit_distance(a, b) for a, b in chars); c_tot = sum(len(a) for a, _ in chars) or 1

    gi, pi = [r["intent"] for r in recs], [r[prefix + "intent" if prefix else "pred_intent"] for r in recs]
    acc = sum(g == p for g, p in zip(gi, pi)) / len(recs)
    f1s = []
    for lab in set(gi):
        tp = sum(g == p == lab for g, p in zip(gi, pi)); fp = sum(p == lab != g for g, p in zip(gi, pi))
        fn = sum(g == lab != p for g, p in zip(gi, pi))
        f1s.append(2 * tp / (2 * tp + fp + fn) if tp else 0.0)
    slot_key = prefix + "slots" if prefix else "pred_slots"
    tp = pp = gg = 0; exact = 0
    for r in recs:
        a, b, c = slot_scores(r["gold_slots"], r[slot_key])
        tp += a; pp += b; gg += c
        exact += (r["intent"] == r[prefix + "intent" if prefix else "pred_intent"] and a == c)
    prec, rec_ = (tp / pp if pp else 0.0), (tp / gg if gg else 0.0)
    out = {
        "n": len(recs),
        "intent_accuracy": round(acc, 4), "intent_macro_f1": round(sum(f1s) / len(f1s), 4),
        "slot_precision": round(prec, 4), "slot_recall": round(rec_, 4),
        "slot_f1": round(2 * prec * rec_ / (prec + rec_), 4) if prec + rec_ else 0.0,
        "exact_frame_accuracy": round(exact / len(recs), 4),
    }
    if not prefix:
        out.update(wer=round(w_err / w_tot, 4), cer=round(c_err / c_tot, 4))
    return out


def calibration(recs, threshold):
    correct = [r["intent"] == r["pred_intent"] and slot_scores(r["gold_slots"], r["pred_slots"])[0] ==
               slot_scores(r["gold_slots"], r["pred_slots"])[2] for r in recs]
    bins = defaultdict(list)
    for r, c in zip(recs, correct):
        bins[min(9, int(r["confidence"] * 10))].append((r["confidence"], c))
    ece, table = 0.0, []
    for b in range(10):
        items = bins.get(b, [])
        if not items:
            continue
        conf = sum(x for x, _ in items) / len(items); acc = sum(c for _, c in items) / len(items)
        ece += len(items) / len(recs) * abs(conf - acc)
        table.append({"bin": f"{b / 10:.1f}-{(b + 1) / 10:.1f}", "n": len(items), "avg_conf": round(conf, 3), "accuracy": round(acc, 3)})
    hi = [c for r, c in zip(recs, correct) if r["confidence"] >= threshold]
    return {"ece": round(ece, 4), "reliability": table, "threshold": threshold,
            "coverage_above_threshold": round(len(hi) / len(recs), 4),
            "accuracy_above_threshold": round(sum(hi) / len(hi), 4) if hi else None,
            "accuracy_below_threshold": round((sum(correct) - sum(hi)) / (len(recs) - len(hi)), 4) if len(recs) > len(hi) else None}


def pctl(xs, q):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def write_report(recs, out_dir, oracle, provider=""):
    overall = metrics(recs)
    groups = {f"noise={k}": metrics([r for r in recs if r.get("noise") == k]) for k in sorted({r.get("noise") for r in recs})}
    groups.update({f"mix={k}": metrics([r for r in recs if r.get("language_mix") == k]) for k in sorted({r.get("language_mix") for r in recs})})
    cal = calibration(recs, LOW_CONFIDENCE)
    lat = [r["latency_ms"] for r in recs]
    m = {"overall": overall, "groups": groups, "calibration": cal,
         "latency_ms": {"p50": pctl(lat, .5), "p90": pctl(lat, .9)},
         "audio_minutes": round(sum(r["duration_s"] for r in recs) / 60, 2),
         "speakers": len({r.get("speaker") for r in recs}),
         "errors": sum(1 for r in recs if r.get("error")), "nlu_fallbacks": sum(1 for r in recs if r.get("nlu_fallback"))}
    if oracle:
        m["oracle_nlu_on_reference_text"] = metrics(recs, prefix="oracle_")
    (out_dir / "metrics.json").write_text(json.dumps(m, indent=2), encoding="utf-8")

    cols = ["n", "wer", "cer", "intent_accuracy", "intent_macro_f1", "slot_f1", "exact_frame_accuracy"]
    lines = [f"# BHASHA AI 2.0 — evaluation report ({datetime.now():%Y-%m-%d %H:%M})", "",
             f"Test set: **{len(recs)} clips, {m['audio_minutes']} min of audio, {m['speakers']} speakers**  ",
             f"Pipeline: ffmpeg denoise → ASR **{provider}** → NLU **{nlu.provider()}**  ",
             f"Errors: {m['errors']} · NLU fallbacks to rules: {m['nlu_fallbacks']} · Latency p50 {m['latency_ms']['p50']} ms, p90 {m['latency_ms']['p90']} ms", "",
             "| slice | " + " | ".join(cols) + " |", "|" + "---|" * (len(cols) + 1)]
    for name, g in [("overall", overall), *groups.items()]:
        lines.append(f"| {name} | " + " | ".join(str(g.get(c, "")) for c in cols) + " |")
    if oracle:
        o = m["oracle_nlu_on_reference_text"]
        lines += ["", "## ASR vs NLU error split",
                  f"NLU on the *reference* transcripts: intent acc {o['intent_accuracy']}, slot F1 {o['slot_f1']}, exact frame {o['exact_frame_accuracy']}.",
                  f"The gap to the full pipeline ({overall['exact_frame_accuracy']}) is the cost of ASR errors."]
    lines += ["", "## Confidence calibration",
              f"ECE = **{cal['ece']}** (lower is better). With threshold {cal['threshold']}: "
              f"{pct(cal['coverage_above_threshold'])} of requests run without an extra check, at {pct(cal['accuracy_above_threshold'])} frame accuracy; "
              f"below the threshold accuracy is {pct(cal['accuracy_below_threshold'])} (those get a confirmation question).", "",
              "| confidence bin | n | avg confidence | actual accuracy |", "|---|---|---|---|"]
    lines += [f"| {b['bin']} | {b['n']} | {b['avg_conf']} | {b['accuracy']} |" for b in cal["reliability"]]
    conf_pairs = Counter((r["intent"], r["pred_intent"]) for r in recs if r["intent"] != r["pred_intent"])
    if conf_pairs:
        lines += ["", "## Most common intent confusions", "| gold | predicted | count |", "|---|---|---|"]
        lines += [f"| {g} | {p} | {n} |" for (g, p), n in conf_pairs.most_common(10)]
    (out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return m


def pct(x):
    return "n/a" if x is None else f"{x * 100:.1f}%"


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(ROOT / "data" / "manifest.csv"))
    ap.add_argument("--limit", type=int)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--oracle", action="store_true")
    ap.add_argument("--auto-language", action="store_true", help="let the recogniser guess each clip's language")
    ap.add_argument("--asr", default=os.getenv("ASR_PROVIDER", "whisper"),
                    help="comma-separated: whisper, whisper-base, sarvam")
    a = ap.parse_args()
    global AUTO_LANG
    AUTO_LANG = a.auto_language
    rows = load_rows(Path(a.manifest))[: a.limit]
    if not rows:
        sys.exit("No clips yet: record them on the phone page (/collect) and run eval/fetch_testset.py, "
                 "or use the app's Test Set page.")
    sem = asyncio.Semaphore(a.concurrency)
    run_dir = ROOT / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")
    summary = {}
    for provider in [p.strip() for p in a.asr.split(",") if p.strip()]:
        print(f"== ASR: {provider}")
        recs = []
        jobs = [run_one(r, sem, a.oracle, provider, Path(a.manifest).parent) for r in rows]
        for i, coro in enumerate(asyncio.as_completed(jobs), 1):
            recs.append(await coro)
            print(f"\r{i}/{len(rows)} clips", end="", flush=True)
        print()
        out_dir = run_dir / provider
        out_dir.mkdir(parents=True)
        with open(out_dir / "predictions.jsonl", "w", encoding="utf-8") as fh:
            for r in recs:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        m = write_report(recs, out_dir, a.oracle, provider)
        summary[provider] = m
        print(json.dumps(m["overall"], indent=2))
    # side-by-side table: the headline slide
    cols = ["wer", "cer", "intent_accuracy", "slot_f1", "exact_frame_accuracy"]
    lines = ["# ASR comparison on the local test set", "",
             "| ASR | " + " | ".join(cols) + " | WER noisy | ECE | p50 latency ms |",
             "|" + "---|" * (len(cols) + 4)]
    for prov, m in summary.items():
        noisy = [g for k, g in m["groups"].items() if k.startswith("noise=") and "noisy" in k]
        noisy_wer = round(sum(g["wer"] * g["n"] for g in noisy) / max(1, sum(g["n"] for g in noisy)), 4) if noisy else ""
        lines.append(f"| {prov} | " + " | ".join(str(m["overall"].get(c, "")) for c in cols) +
                     f" | {noisy_wer} | {m['calibration']['ece']} | {m['latency_ms']['p50']} |")
    (run_dir / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"Reports: {run_dir}")

if __name__ == "__main__":
    asyncio.run(main())
