"""Publish the demo to Hugging Face Spaces (free CPU) in one command.

Before the first run, sign in to Hugging Face yourself (a browser page or a token you paste into your own
terminal; this script never asks for or stores credentials):

    backend\\venv\\Scripts\\hf auth login

Then:

    backend\\venv\\Scripts\\python deploy\\publish.py                   # models + app
    backend\\venv\\Scripts\\python deploy\\publish.py --skip-models     # app code only (after code changes)

It (1) uploads the trained models to a model repo, (2) creates a Docker Space and sets MODEL_REPO, and
(3) uploads the app. Hugging Face then builds the container (about 10 minutes) and serves it over HTTPS.
"""
import argparse
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deploy"))

SPACE_README = """---
title: BHASHA AI 2.0
emoji: 🗣️
colorFrom: indigo
colorTo: green
sdk: docker
app_port: 7860
pinned: false
license: apache-2.0
short_description: Code-mixed Indian speech to action (Kanglish, Hinglish, Tenglish)
---

# BHASHA AI 2.0, by team VOXNOVA

Speak a code-mixed request ("Charminar nunchi Kukatpally ki cab book cheyyandi", "naale belige Majestic inda
Whitefield ge metro ticket beku") and the assistant transcribes it with our own speech models, works out the
action and its details with our own intent model, asks for anything missing, confirms money actions, and does it.

* Speech: Whisper models per language (Kannada fine-tuned by us with street-noise augmentation), on CPU.
* Understanding: our MuRIL-based joint intent + slot model.
* Models: https://huggingface.co/{models_repo}

Ticket, ride and delivery bookings are simulated demo services; reminders and map directions are real.
`/collect` is the team's phone recorder for the evaluation test set (needs the team code).
This free CPU Space sleeps when unused: the first visit after a while takes a minute or two to wake up.
"""

APP_FILES = ["Dockerfile", "backend/requirements.txt", "deploy/models.py"]
APP_DIRS = ["backend/app", "frontend/src"]
FRONTEND_FILES = ["frontend/index.html", "frontend/package.json", "frontend/package-lock.json", "frontend/vite.config.js"]


def stage(models_repo: str) -> Path:
    d = Path(tempfile.mkdtemp(prefix="voxnova-space-"))
    for f in APP_FILES + FRONTEND_FILES:
        (d / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, d / f)
    for sub in APP_DIRS:
        shutil.copytree(ROOT / sub, d / sub, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (d / "README.md").write_text(SPACE_README.format(models_repo=models_repo), encoding="utf-8")
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--space", default="bhasha-ai", help="Space name (default bhasha-ai)")
    ap.add_argument("--models-repo", default="voxnova-models", help="model repo name (default voxnova-models)")
    ap.add_argument("--skip-models", action="store_true", help="don't upload models (they are already there)")
    a = ap.parse_args()

    from huggingface_hub import HfApi
    api = HfApi()
    try:
        user = api.whoami()["name"]
    except Exception:
        raise SystemExit("Not signed in. Run:  backend\\venv\\Scripts\\hf auth login   (then rerun this script)")
    models_repo, space = f"{user}/{a.models_repo}", f"{user}/{a.space}"

    if not a.skip_models:
        import models
        models.upload(models_repo, private=False)

    testset = f"{user}/voxnova-testset"
    api.create_repo(testset, repo_type="dataset", private=True, exist_ok=True)   # phone recordings: never public
    api.create_repo(space, repo_type="space", space_sdk="docker", exist_ok=True)
    api.add_space_variable(space, "MODEL_REPO", models_repo)
    api.add_space_variable(space, "TESTSET_REPO", testset)
    staged = stage(models_repo)
    print("uploading app to", space)
    api.upload_folder(repo_id=space, repo_type="space", folder_path=str(staged), commit_message="Deploy BHASHA AI 2.0")
    shutil.rmtree(staged, ignore_errors=True)
    host = f"{user}-{a.space}".lower().replace("_", "-")
    print(f"\nSpace: https://huggingface.co/spaces/{space}  (build log is there; about 10 minutes)")
    print(f"App:   https://{host}.hf.space")
    print(f"Phone recorder: https://{host}.hf.space/collect  (needs two Space secrets, set once in the Space's\n"
          f"  Settings -> Variables and secrets: COLLECT_CODE = a team code you choose, and HF_TOKEN = a Hugging Face\n"
          f"  token with write access to {testset}; recordings then sync to that private dataset)")


if __name__ == "__main__":
    main()
