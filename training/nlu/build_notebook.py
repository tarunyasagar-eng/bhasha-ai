"""Builds train_nlu_kaggle.ipynb, embedding generate_data.py and train_nlu.py verbatim
(so the notebook runs exactly the code that is tested locally).

    python training/nlu/build_notebook.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
cells = []


def md(s):
    cells.append({"cell_type": "markdown", "metadata": {}, "source": s.strip("\n").splitlines(keepends=True)})


def code(s):
    cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
                  "source": s.strip("\n").splitlines(keepends=True)})


md("""
# VOXNOVA: training the code-mixed intent + slot model (Kaggle)

Trains our own understanding model: **MuRIL** (`google/muril-base-cased`, Google's encoder for 17 Indian
languages including romanised text, Apache-2.0), with a sentence-level intent head and a word-level slot
head. It learns from about 55,000 synthetic Kanglish / Hinglish / Tenglish / English utterances with
speech-recognition-style noise. Some templates, places and dishes are **held out** so the test score shows
generalisation, not memorisation.

**Settings (right-hand panel):** Accelerator = **GPU T4 x2** (or P100) · Internet = **On** (needs a
phone-verified Kaggle account) · then **Run All**. GPU time is about 25–35 minutes.

**Output:** `voxnova-nlu.zip` (about 240 MB) in the Output tab. It contains the int8 ONNX model, the tokenizer,
and `config.json` with labels, the calibration temperature and test metrics.
""")
code("!pip -q install onnx onnxruntime onnxscript onnx_ir indic-transliteration\n!nvidia-smi --query-gpu=name,memory.total --format=csv")
code("%%writefile lexicon.py\n" + (HERE.parents[1] / "backend" / "app" / "lexicon.py").read_text(encoding="utf-8"))
code("%%writefile generate_data.py\n" + (HERE / "generate_data.py").read_text(encoding="utf-8"))
code("%%writefile train_nlu.py\n" + (HERE / "train_nlu.py").read_text(encoding="utf-8"))
code("!python generate_data.py --out data --n-per-intent 5000")
code("!python train_nlu.py --data data --out voxnova-nlu --epochs 3 --batch 32")
code("""
import json
cfg = json.load(open("voxnova-nlu/config.json"))
for k in ("test_metrics_torch", "test_metrics_onnx_int8"):
    m = cfg[k]; print(k, {x: m[x] for x in ("intent_accuracy", "slot_f1", "exact_frame_accuracy") if x in m})
print("temperature", cfg["temperature"])
from IPython.display import FileLink
FileLink("voxnova-nlu.zip")
""")
md("""
## Use it in the app
1. Download `voxnova-nlu.zip` (the link above, or the Output tab) and unzip it into `backend/models/voxnova-nlu/`.
2. In `backend/.env` set `NLU_PROVIDER=local`, then restart the backend.
""")

nb = {"cells": cells, "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3"},
                                   "accelerator": "GPU"}, "nbformat": 4, "nbformat_minor": 4}
out = HERE / "train_nlu_kaggle.ipynb"
out.write_text(json.dumps(nb, indent=1, ensure_ascii=False), encoding="utf-8")
print("wrote", out)
