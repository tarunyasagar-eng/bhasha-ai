"""Move the trained models between this machine and a Hugging Face model repository.

The models are too large for GitHub, so they live in a Hugging Face model repo and the Docker image downloads
them at build time.

    # once, on the laptop (after `hf auth login`): upload everything in backend/models that the app uses
    python deploy/models.py upload --repo <your-hf-username>/voxnova-models

    # inside the Docker build (or on a fresh machine): download into backend/models
    python deploy/models.py download --repo <your-hf-username>/voxnova-models
"""
import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "backend" / "models"

# What the app needs at run time. Fine-tuned speech models are used when present, published ones otherwise.
WANTED = ["voxnova-nlu", "voxnova-nlu-newtypes", "voxnova-whisper-kn-ct2", "voxnova-whisper-te-ct2", "voxnova-whisper-hi-ct2",
          "whisper-telugu-small-ct2", "whisper-hindi-small-ct2"]

CARD = """---
license: apache-2.0
language: [kn, te, hi, en]
tags: [speech-recognition, intent-classification, slot-filling, code-mixed, indian-languages]
---
# VOXNOVA models (BHASHA AI 2.0)

Models behind the BHASHA AI 2.0 voice-to-action prototype (AICUXORA 2027, PS-02: code-mixed speech-to-intent).

| Folder | What it is | Built from |
|---|---|---|
| `voxnova-nlu` | Joint intent + slot model, ONNX (4-bit weight-only), trained on synthetic Kanglish/Hinglish/Tenglish | [google/muril-base-cased](https://huggingface.co/google/muril-base-cased) (Apache-2.0) |
| `voxnova-nlu-newtypes` | Same architecture with 17 request types (adds shopping, movies, messages, media, Windows controls); consulted only when an app or device word is heard | google/muril-base-cased (Apache-2.0) |
| `voxnova-whisper-kn-ct2` | Kannada speech recognition, LoRA fine-tuned with street-noise augmentation, CTranslate2 int8 | [vasista22/whisper-kannada-small](https://huggingface.co/vasista22/whisper-kannada-small) (Apache-2.0) on [AI4Bharat IndicVoices](https://huggingface.co/datasets/ai4bharat/IndicVoices) (CC-BY-4.0) |
| `voxnova-whisper-hi-ct2` | Hindi, same recipe on [Google FLEURS](https://huggingface.co/datasets/google/fleurs) (CC-BY-4.0) | vasista22/whisper-hindi-small (Apache-2.0) |
| `whisper-telugu-small-ct2` / `whisper-hindi-small-ct2` | The published language-adapted models, converted to CTranslate2 int8 (used if a fine-tune is absent) | vasista22 (Apache-2.0) |

Whisper: OpenAI (MIT). Training notebooks and code: see the project repository.
"""


def upload(repo: str, private: bool):
    from huggingface_hub import HfApi
    api = HfApi()
    api.create_repo(repo, repo_type="model", private=private, exist_ok=True)
    readme = MODELS / "README.md"
    readme.write_text(CARD, encoding="utf-8")
    present = [d for d in WANTED if (MODELS / d).is_dir()]
    # a published model is only a fallback: skip it when our fine-tune for that language is there
    for lang, name in (("kn", "kannada"), ("te", "telugu"), ("hi", "hindi")):
        if f"voxnova-whisper-{lang}-ct2" in present and f"whisper-{name}-small-ct2" in present:
            present.remove(f"whisper-{name}-small-ct2")
    print("uploading:", ", ".join(present))
    api.upload_folder(repo_id=repo, folder_path=str(MODELS), repo_type="model",
                      allow_patterns=["README.md"] + [f"{d}/**" for d in present],
                      commit_message="Upload VOXNOVA models")
    print(f"done: https://huggingface.co/{repo}")


def upload_one(repo: str, folder: str):
    """Upload a single model folder (and the card) without re-hashing every other model."""
    from huggingface_hub import HfApi
    (MODELS / "README.md").write_text(CARD, encoding="utf-8")
    HfApi().upload_folder(repo_id=repo, folder_path=str(MODELS), repo_type="model",
                          allow_patterns=["README.md", f"{folder}/**"], commit_message=f"Upload {folder}")
    print(f"done: https://huggingface.co/{repo}/tree/main/{folder}")


def download(repo: str):
    from huggingface_hub import snapshot_download
    MODELS.mkdir(parents=True, exist_ok=True)
    path = snapshot_download(repo, repo_type="model", local_dir=str(MODELS), token=os.getenv("HF_TOKEN"))
    print("models in", path, ":", sorted(p.name for p in MODELS.iterdir() if p.is_dir()))
    # stock Whisper for English and for the spoken-language guess
    from faster_whisper.utils import download_model
    for size in ("small", "base"):
        download_model(size)
    print("stock whisper small/base cached")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["upload", "download"])
    ap.add_argument("--repo", required=True, help="<hf-username>/voxnova-models")
    ap.add_argument("--private", action="store_true", help="upload: make the model repo private")
    ap.add_argument("--only", help="upload: just this model folder, e.g. voxnova-nlu-newtypes")
    a = ap.parse_args()
    if a.action == "download":
        download(a.repo)
    elif a.only:
        upload_one(a.repo, a.only)
    else:
        upload(a.repo, a.private)
