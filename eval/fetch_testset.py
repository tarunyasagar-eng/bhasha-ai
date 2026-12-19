"""Download the clips recorded on phones (the /collect page) from the private Hugging Face dataset.

    backend\\venv\\Scripts\\python eval\\fetch_testset.py              # uses <your-hf-user>/voxnova-testset
    backend\\venv\\Scripts\\python eval\\fetch_testset.py --repo someone/voxnova-testset

Needs `hf auth login` on this computer with the account that owns the dataset. Files go to eval/data/collected/,
where eval/eval.py picks them up. Prints a summary: minutes per language, noise level and speaker.
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

DEST = Path(__file__).resolve().parent / "data" / "collected"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", help="default: <your-hf-user>/voxnova-testset")
    a = ap.parse_args()
    from huggingface_hub import HfApi, snapshot_download
    repo = a.repo or f"{HfApi().whoami()['name']}/voxnova-testset"
    snapshot_download(repo, repo_type="dataset", local_dir=str(DEST))
    labels = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((DEST / "labels").glob("*.json"))]
    missing = [l["audio"] for l in labels if not (DEST / l["audio"]).exists()]
    total = sum(l.get("duration_s", 0) for l in labels)
    print(f"{len(labels)} clips, {total / 60:.1f} minutes in {DEST}")
    for key in ("language_mix", "noise", "speaker", "intent"):
        mins = defaultdict(float)
        for l in labels:
            mins[l.get(key) or "?"] += l.get("duration_s", 0) / 60
        print(f"  by {key}: " + ", ".join(f"{k} {v:.1f} min" for k, v in sorted(mins.items(), key=lambda x: -x[1])))
    edited = sum(1 for l in labels if l.get("labels_edited"))
    print(f"  labels changed by the speaker: {edited}   cards covered: {len(Counter(l['card_id'] for l in labels))}")
    if missing:
        print(f"  WARNING: {len(missing)} label files have no audio yet (still syncing?)")
    if total < 3600:
        print(f"  {60 - total / 60:.0f} more minutes to reach the 1-hour test set")


if __name__ == "__main__":
    main()
