"""Run the VOXNOVA training notebooks on Kaggle GPUs and install the results, hands-free.

Needs the Kaggle CLI signed in once (`kaggle auth login`). This script never reads or prints credentials.

    python training/kaggle_run.py run nlu        # push -> wait -> download -> install into backend/models
    python training/kaggle_run.py run whisper
    python training/kaggle_run.py push whisper --no-run   # create it without running (to attach HF_TOKEN in the UI)
    python training/kaggle_run.py status nlu
    python training/kaggle_run.py fetch nlu      # download + install the latest successful output
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "training" / ".kaggle_build"
BACKEND = ROOT / "backend"

JOBS = {
    "nlu": {"notebook": ROOT / "training/nlu/train_nlu_kaggle.ipynb", "slug": "voxnova-nlu-training",
            "title": "voxnova nlu training", "zip": "voxnova-nlu.zip", "model_dir": "models/voxnova-nlu",
            "timeout_min": 75, "env": {"NLU_PROVIDER": "local", "NLU_MODEL": "models/voxnova-nlu"},
            "metrics_file": "config.json"},
    "whisper": {"notebook": ROOT / "training/finetune_whisper_lora_kaggle.ipynb", "slug": "voxnova-whisper-lora",
                "title": "voxnova whisper lora", "zip": "voxnova-whisper-kn-ct2.zip",
                "model_dir": "models/voxnova-whisper-kn-ct2", "timeout_min": 140,
                "env": {"WHISPER_MODEL": "models/voxnova-whisper-kn-ct2"},   # backup/offline recogniser; Sarvam stays primary
                "metrics_file": "finetune_metrics.json"},
}
for _code in ("te", "hi"):
    JOBS[f"whisper-{_code}"] = {
        "notebook": ROOT / f"training/finetune_whisper_lora_kaggle_{_code}.ipynb", "slug": f"voxnova-whisper-lora-{_code}",
        "title": f"voxnova whisper lora {_code}", "zip": f"voxnova-whisper-{_code}-ct2.zip",
        "model_dir": f"models/voxnova-whisper-{_code}-ct2", "timeout_min": 140, "env": {},
        "metrics_file": "finetune_metrics.json"}


def kaggle(*args, check=True, capture=True):
    exe = Path(sys.executable).with_name("kaggle.exe" if sys.platform == "win32" else "kaggle")
    cmd = [str(exe) if exe.exists() else "kaggle", *args]
    env = dict(os.environ)
    if args[:2] != ("config", "view"):
        # Use the browser sign-in (~/.kaggle/credentials.json). An empty config dir stops a stale legacy
        # kaggle.json key from shadowing it; the CLI accepts legacy keys without checking them first.
        empty = BUILD / "empty_config"; empty.mkdir(parents=True, exist_ok=True)
        env["KAGGLE_CONFIG_DIR"] = str(empty)
    r = subprocess.run(cmd, capture_output=capture, text=True, encoding="utf-8", errors="replace", env=env)
    if check and r.returncode != 0:
        raise SystemExit(f"kaggle {' '.join(args)} failed:\n{(r.stdout or '') + (r.stderr or '')}")
    return (r.stdout or "") + (r.stderr or "")


def username(cli_user=None):
    if cli_user:
        return cli_user
    m = re.search(r"username:\s*(\S+)", kaggle("config", "view"))
    if not m or m.group(1) == "None":
        raise SystemExit("Could not find your Kaggle username; pass --user <name>.")
    return m.group(1)


def kernel_id(job, user):
    return f"{user}/{JOBS[job]['slug']}"


def push(job, user, run=True):
    j = JOBS[job]
    d = BUILD / job
    shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True)
    shutil.copy(j["notebook"], d / j["notebook"].name)
    meta = {"id": kernel_id(job, user), "title": j["title"], "code_file": j["notebook"].name,
            "language": "python", "kernel_type": "notebook", "is_private": "true", "enable_gpu": "true",
            "enable_internet": "true", "machine_shape": "NvidiaTeslaT4", "dataset_sources": [],
            "competition_sources": [], "kernel_sources": [], "model_sources": []}
    (d / "kernel-metadata.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    args = ["kernels", "push", "-p", str(d), "-t", str(j["timeout_min"] * 60)]
    if not run:
        args.append("--no-run")
    out = kaggle(*args)
    print(out.strip())
    print(f"https://www.kaggle.com/code/{kernel_id(job, user)}")


def status(job, user):
    out = kaggle("kernels", "status", kernel_id(job, user), check=False).lower()
    for s in ("complete", "error", "cancel", "running", "queued"):
        if s in out:
            return s, out.strip()
    return "unknown", out.strip()


def wait(job, user, poll=60):
    t0, last = time.time(), None
    while True:
        s, raw = status(job, user)
        if s != last:
            print(f"[{time.strftime('%H:%M:%S')}] {job}: {s}  ({(time.time() - t0) / 60:.0f} min)", flush=True)
            last = s
        if s == "complete":
            return True
        if s in ("error", "cancel"):
            print(raw)
            print(f"Log: https://www.kaggle.com/code/{kernel_id(job, user)}  (open the version's Logs tab)")
            return False
        if s == "unknown" and "authenticat" in raw:
            raise SystemExit(raw)
        time.sleep(poll)


def set_env(updates):
    env = BACKEND / ".env"
    lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    for k, v in updates.items():
        pat = re.compile(rf"^\s*#?\s*{re.escape(k)}=")
        for i, line in enumerate(lines):
            if pat.match(line):
                lines[i] = f"{k}={v}"; break
        else:
            lines.append(f"{k}={v}")
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")


def fetch(job, user):
    j = JOBS[job]
    out_dir = BUILD / f"{job}-output"
    shutil.rmtree(out_dir, ignore_errors=True); out_dir.mkdir(parents=True)
    print(f"Downloading {j['zip']} ...", flush=True)
    kaggle("kernels", "output", kernel_id(job, user), "-p", str(out_dir), "-o",
           "--file-pattern", re.escape(j["zip"]) + "$")
    found = list(out_dir.rglob(j["zip"]))
    if not found:
        raise SystemExit(f"{j['zip']} not in the kernel output; the run may have failed before export.")
    target = BACKEND / j["model_dir"]
    shutil.rmtree(target, ignore_errors=True); target.mkdir(parents=True)
    zipfile.ZipFile(found[0]).extractall(target)
    set_env(j["env"])
    print(f"Installed into {target} and updated backend/.env ({', '.join(f'{k}={v}' for k, v in j['env'].items())})")
    mf = target / j["metrics_file"]
    if mf.exists():
        m = json.loads(mf.read_text(encoding="utf-8"))
        if job == "nlu":
            for k in ("test_metrics_torch", "test_metrics_onnx_int8"):
                t = m.get(k, {})
                print(k, {x: t.get(x) for x in ("intent_accuracy", "slot_f1", "exact_frame_accuracy",
                                                 "cpu_latency_ms_p50", "intent_ece_calibrated") if x in t})
        else:
            for name in m.get("before", {}):
                print(f"{name}: WER {m['before'][name]['wer']} -> {m['after'][name]['wer']}, "
                      f"CER {m['before'][name]['cer']} -> {m['after'][name]['cer']}")
    shutil.rmtree(out_dir, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["run", "push", "status", "wait", "fetch"])
    ap.add_argument("job", choices=list(JOBS))
    ap.add_argument("--user")
    ap.add_argument("--no-run", action="store_true")
    a = ap.parse_args()
    user = username(a.user)
    if a.action == "push":
        push(a.job, user, run=not a.no_run)
    elif a.action == "status":
        print(status(a.job, user)[1])
    elif a.action == "wait":
        sys.exit(0 if wait(a.job, user) else 1)
    elif a.action == "fetch":
        fetch(a.job, user)
    else:
        push(a.job, user)
        time.sleep(30)
        if not wait(a.job, user):
            sys.exit(1)
        fetch(a.job, user)


if __name__ == "__main__":
    main()
