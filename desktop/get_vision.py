"""Download the screen-understanding model once: llama.cpp (CPU build) + Qwen3-VL 2B (about 1.6 GB in total).

    backend\\venv\\Scripts\\python desktop\\get_vision.py

Sources: the official ggml-org/llama.cpp GitHub release (its SHA-256 is checked against GitHub's published digest)
and the official Qwen/Qwen3-VL-2B-Instruct-GGUF repository on Hugging Face (Apache-2.0).
Files go to %LOCALAPPDATA%\\BhashaAI\\vision (outside the repository).
"""
import hashlib
import io
import sys
import zipfile
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vision import DIR, MMPROJ, MODEL, SERVER  # noqa: E402

LLAMA_TAG = "b13522"
LLAMA_ASSET = f"llama-{LLAMA_TAG}-bin-win-cpu-x64.zip"


def get_llama():
    if SERVER.exists():
        return print("llama.cpp: already there")
    rel = requests.get(f"https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/{LLAMA_TAG}", timeout=30).json()
    asset = next(a for a in rel["assets"] if a["name"] == LLAMA_ASSET)
    print(f"llama.cpp: downloading {LLAMA_ASSET} ({asset['size'] / 1e6:.0f} MB)")
    data = requests.get(asset["browser_download_url"], timeout=300).content
    want = asset["digest"].split(":", 1)[1]
    if hashlib.sha256(data).hexdigest() != want:
        sys.exit("llama.cpp: checksum does not match GitHub's; not installing.")
    zipfile.ZipFile(io.BytesIO(data)).extractall(SERVER.parent)
    print("llama.cpp: checksum OK, installed")


def _download(url: str, dest: Path, sha256: str):
    """Stream to dest.part, resuming after a dropped connection, then check the SHA-256."""
    part = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(6):
        have = part.stat().st_size if part.exists() else 0
        try:
            with requests.get(url, headers={"Range": f"bytes={have}-"} if have else {}, stream=True, timeout=60) as r:
                if r.status_code == 416:          # already complete
                    break
                r.raise_for_status()
                with open(part, "ab" if have and r.status_code == 206 else "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
            break
        except requests.RequestException as e:
            print(f"   connection dropped ({e.__class__.__name__}), resuming ({attempt + 1}/6)")
    h = hashlib.sha256()
    with open(part, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    if h.hexdigest() != sha256:
        part.unlink()
        sys.exit(f"{dest.name}: checksum does not match Hugging Face's; deleted, run again.")
    part.rename(dest)


def get_model():
    from huggingface_hub import HfApi
    repo = "Qwen/Qwen3-VL-2B-Instruct-GGUF"
    files = {s.rfilename: s for s in HfApi().model_info(repo, files_metadata=True).siblings}
    for f in (MODEL, MMPROJ):
        if f.exists():
            print(f"{f.name}: already there")
            continue
        meta = files[f.name]
        print(f"{f.name}: downloading ({meta.size / 1e9:.2f} GB)")
        _download(f"https://huggingface.co/{repo}/resolve/main/{f.name}", f, meta.lfs.sha256)
        print(f"{f.name}: checksum OK")


if __name__ == "__main__":
    DIR.mkdir(parents=True, exist_ok=True)
    get_llama()
    get_model()
    print("Done:", DIR)
