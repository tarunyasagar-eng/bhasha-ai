"""Generates the Whisper LoRA fine-tuning notebooks for Colab and Kaggle from one source.

Run:  python training/build_notebook.py
Writes training/finetune_whisper_lora.ipynb (Colab) and training/finetune_whisper_lora_kaggle.ipynb (Kaggle).
"""
import json
from pathlib import Path


LANGS = {
    # code: (Whisper language, base model, dataset, dataset config, output name)
    "kn": ("kannada", "vasista22/whisper-kannada-small", "ai4bharat/IndicVoices", "kannada", "voxnova-whisper-kn"),
    "te": ("telugu", "vasista22/whisper-telugu-small", "google/fleurs", "te_in", "voxnova-whisper-te"),
    "hi": ("hindi", "vasista22/whisper-hindi-small", "google/fleurs", "hi_in", "voxnova-whisper-hi"),
}


def build(platform: str, lang: str = "kn") -> dict:
    kaggle = platform == "kaggle"
    LANGUAGE, BASE, DATASET, DS_CONFIG, OUTNAME = LANGS[lang]
    gated = DATASET == "ai4bharat/IndicVoices"
    cells = []

    def md(s):
        cells.append({"cell_type": "markdown", "metadata": {}, "source": s.strip("\n").splitlines(keepends=True)})

    def code(s):
        cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
                      "source": s.strip("\n").splitlines(keepends=True)})

    setup = (r"""
**Kaggle setup (right-hand panel, before running anything)**
1. **Accelerator: GPU T4 x2** (this notebook uses one of the two GPUs) or **P100**. **Internet: On**.
2. On Hugging Face, open https://huggingface.co/datasets/ai4bharat/IndicVoices and accept the terms.
   Then create a *read* token (Settings → Access Tokens).
3. Kaggle menu **Add-ons → Secrets**: add a secret named `HF_TOKEN` with that token, and tick it for this notebook.
4. Optional, via **Add Input → Upload** (as a Kaggle dataset):
   - your team's code-mixed **practice** clips: the `eval/data` folder with `manifest.csv` and `audio/` (**not** the final test set)
   - a folder of **street-noise** WAV/MP3 recordings with no speech in them; put the word `noise` in the dataset or folder name
5. Run it with **Save Version → Save & Run All (Commit)**. It then runs in the background, so you can close the
   tab, and the output stays in that version's **Output** tab.

**GPU budget:** about 100 minutes in total: 15 min data, 3 min baseline, **training capped at `TRAIN_MINUTES`
(45 by default)**, 5 min evaluation and export. Lower `TRAIN_MINUTES` if you have less quota.
""" if kaggle else r"""
**Before you start**
1. Runtime → Change runtime type → **T4 GPU**.
2. On Hugging Face, open https://huggingface.co/datasets/ai4bharat/IndicVoices and accept the terms.
3. Create a Hugging Face *read* token (Settings → Access Tokens). You will paste it into the login box below.
4. Optional: upload `street_noise.zip` (a few minutes of WAV recordings of traffic and markets, with no speech)
   and `dev_clips.zip` (clips recorded on the app's Test Set page, but **not** your final test set).

Expected time on a T4: about 20 min for data loading, training capped at `TRAIN_MINUTES`, and 10 min to evaluate and export.
""")
    md(r"""
# VOXNOVA: LoRA fine-tuning Whisper for noisy code-mixed speech

Fine-tunes **`vasista22/whisper-kannada-small`** (Whisper-small already adapted to Kannada, Apache-2.0)
with **LoRA** on **AI4Bharat IndicVoices** (spontaneous Kannada speech, CC-BY-4.0). Training audio is
corrupted on the fly with **street-noise augmentation** so the model learns to hear through traffic,
crowds and cheap phone mics. Optionally it also learns from your team's own code-mixed *dev* clips.

The output is a CTranslate2 int8 model that the VOXNOVA backend runs **on CPU** through `faster-whisper`.
""" + setup + r"""
Attribution: OpenAI Whisper (MIT) · vasista22/whisper-kannada-small (Apache-2.0) · AI4Bharat IndicVoices (CC-BY-4.0) ·
Hugging Face transformers, peft, datasets (Apache-2.0) · audiomentations (MIT) · CTranslate2 / faster-whisper (MIT).
""")

    code((r"""
import os
os.environ["CUDA_VISIBLE_DEVICES"] = "0"     # Kaggle T4 x2: train on one GPU (LoRA + DataParallel is fragile)
os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
""" if kaggle else "") + r"""
!pip -q install "transformers>=4.44,<5" "peft>=0.12,<1.0" "datasets>=2.20,<4.0" accelerate audiomentations \
    jiwer librosa soundfile "ctranslate2>=4.3" sentencepiece
!pip -q uninstall -y torchao   # Kaggle's preinstalled torchao is too old for peft, and LoRA doesn't need it
!nvidia-smi --query-gpu=name,memory.total --format=csv
import peft, transformers, audiomentations, jiwer, ctranslate2   # fail fast, before any data is downloaded
print("peft", peft.__version__, "| transformers", transformers.__version__)
""")

    code(f"""
# ----------------------------- configuration -----------------------------
LANGUAGE   = "{LANGUAGE}"          # Whisper language name
LANG_CODE  = "{lang}"               # Whisper language code
BASE_MODEL = "{BASE}"
DATASET    = "{DATASET}"     # IndicVoices (gated, spontaneous) or FLEURS (open, read speech)
DS_CONFIG  = "{DS_CONFIG}"
N_TRAIN    = {6000 if kaggle else 8000}               # utterances streamed from IndicVoices for training
N_EVAL     = {250 if kaggle else 400}                # held-out utterances for before/after WER
MAX_SECONDS = 20
MAX_STEPS  = 1500               # optimizer steps (each = 16 clips); upper bound; TRAIN_MINUTES usually stops training first
TRAIN_MINUTES = {45 if kaggle else 90}            # hard wall-clock cap on training, protects your GPU quota
BATCH      = 8                # per step; x GRAD_ACCUM = 16 effective (16 per step runs out of T4 memory)
GRAD_ACCUM = 2
LR         = 5e-4               # constant LR after warm-up, so a time-capped run still ends well trained
LORA_R     = 32
NOISE_PROB = 0.75               # share of training samples that get corrupted
OUT        = "{OUTNAME}"
SEED       = 42
""")

    md("## 1. Log in and load IndicVoices (streamed, so only the clips we use are downloaded)")
    if kaggle:
        code(r"""
from huggingface_hub import login
try:
    from kaggle_secrets import UserSecretsClient
    login(token=UserSecretsClient().get_secret("HF_TOKEN"))
    print("Logged in to Hugging Face with the HF_TOKEN secret")
except Exception as e:
    if DATASET == "ai4bharat/IndicVoices":
        raise SystemExit("Add a Kaggle secret named HF_TOKEN (Add-ons → Secrets) and tick it for this notebook. " + str(e))
    print("No HF_TOKEN secret; fine for the open FLEURS dataset.")
""")
    else:
        code(r"""
from huggingface_hub import notebook_login
notebook_login()
""")

    code(r"""
import random, time, numpy as np
from datasets import load_dataset, Dataset, Audio
random.seed(SEED); np.random.seed(SEED)
t_data = time.time()

def open_split(split):
    if DATASET == "google/fleurs":
        return load_dataset(DATASET, DS_CONFIG, split=split, streaming=True, trust_remote_code=True)
    return load_dataset(DATASET, DS_CONFIG, split=split, streaming=True)

stream = open_split("train")
first = next(iter(stream))
print({k: (type(v).__name__ if not isinstance(v, (str, int, float)) else v) for k, v in first.items()})

# Column names differ between dataset versions: detect them instead of hard-coding.
AUDIO_COL = next(k for k, v in first.items() if isinstance(v, dict) and "array" in v)
TEXT_CANDIDATES = ["verbatim", "text", "transcript", "transcription", "normalized", "sentence"]
TEXT_COL = next(c for c in TEXT_CANDIDATES if c in first and isinstance(first[c], str))
print("audio column:", AUDIO_COL, "| text column:", TEXT_COL)

stream = stream.cast_column(AUDIO_COL, Audio(sampling_rate=16000)).shuffle(seed=SEED, buffer_size=1000)

def take(it, n):
    rows = []
    for ex in it:
        a = ex[AUDIO_COL]["array"].astype(np.float32)
        txt = (ex[TEXT_COL] or "").strip()
        if not txt or len(a) > MAX_SECONDS * 16000 or len(a) < 0.5 * 16000:
            continue
        rows.append({"audio": a, "text": txt})
        if len(rows) % 1000 == 0:
            print(f"  {len(rows)} clips loaded ({time.time() - t_data:.0f}s)", flush=True)
        if len(rows) >= n:
            break
    return rows

if DATASET == "google/fleurs":
    # FLEURS reads the same sentences with several speakers: evaluate on its separate test split, never on train
    test_stream = open_split("test").cast_column(AUDIO_COL, Audio(sampling_rate=16000))
    eval_rows  = take(iter(test_stream), N_EVAL)
    train_rows = take(iter(stream), N_TRAIN)
else:
    it = iter(stream)
    eval_rows  = take(it, N_EVAL)
    train_rows = take(it, N_TRAIN)
print(len(train_rows), "train /", len(eval_rows), "eval utterances;",
      round(sum(len(r["audio"]) for r in train_rows) / 16000 / 3600, 2), "h of training audio;",
      f"{(time.time() - t_data) / 60:.1f} min")
""")

    md("## 2. Optional: your team's own code-mixed dev clips and street-noise recordings")
    if kaggle:
        code(r"""
import os, csv, glob, librosa
dev_rows, dev_eval = [], []
mans = [m for m in glob.glob("/kaggle/input/**/manifest.csv", recursive=True)]
if mans:
    man = mans[0]; root = os.path.dirname(man)
    for r in csv.DictReader(open(man, encoding="utf-8")):
        p = os.path.join(root, r["audio"])
        if os.path.exists(p):
            a, _ = librosa.load(p, sr=16000)
            dev_rows.append({"audio": a.astype(np.float32), "text": r["ref_transcript"].strip()})
    random.shuffle(dev_rows)
    n_hold = max(1, len(dev_rows) // 5)
    dev_eval, dev_train = dev_rows[:n_hold], dev_rows[n_hold:]
    train_rows += dev_train * 5          # upsample: these teach the code-mixed spelling style
    print(len(dev_train), "dev clips added (x5),", len(dev_eval), "held out, from", man)
else:
    print("No manifest.csv under /kaggle/input; training on IndicVoices only.")

NOISE_DIR = None
for d in sorted(glob.glob("/kaggle/input/**/", recursive=True)):
    if "noise" in d.lower() and glob.glob(os.path.join(d, "*.wav")) + glob.glob(os.path.join(d, "*.mp3")):
        NOISE_DIR = d; break
print("Street noise folder:", NOISE_DIR or "none")

# No uploaded noise: fetch the real noise recordings of MUSAN (Snyder, Chen & Povey 2015, openslr.org/17,
# CC BY 4.0 / public domain per file). The archive is 11 GB; it is read as it downloads and only musan/noise/ is
# kept, stopping once that folder has gone by. Capped in time so a slow mirror cannot eat the GPU budget.
if NOISE_DIR is None:
    import tarfile, time, urllib.request
    MUSAN_URLS = ["https://us.openslr.org/resources/17/musan.tar.gz", "https://www.openslr.org/resources/17/musan.tar.gz"]
    out_dir, kept, t0 = "/kaggle/tmp/musan_noise", 0, time.time()
    os.makedirs(out_dir, exist_ok=True)
    for url in MUSAN_URLS:
        try:
            with urllib.request.urlopen(url, timeout=60) as resp, tarfile.open(fileobj=resp, mode="r|gz") as tar:
                seen_noise = False
                for m in tar:
                    if time.time() - t0 > 20 * 60:
                        print("MUSAN: time cap reached"); break
                    if m.name.startswith("musan/noise/") and m.isfile() and m.name.endswith(".wav"):
                        seen_noise = True
                        f = tar.extractfile(m)
                        open(os.path.join(out_dir, os.path.basename(m.name)), "wb").write(f.read()); kept += 1
                    elif seen_noise and not m.name.startswith("musan/noise"):
                        break                     # past the noise folder: no need to download the rest
            if kept:
                break
        except Exception as e:
            print("MUSAN download failed from", url, "-", e)
    print(f"MUSAN noise files kept: {kept} in {(time.time() - t0) / 60:.1f} min")
    if kept >= 50:
        NOISE_DIR = out_dir
print("Noise recordings:", NOISE_DIR or "none (synthetic noise only)")
""")
    else:
        code(r"""
import os, zipfile, csv, glob, librosa
dev_rows = []
if os.path.exists("dev_clips.zip"):
    zipfile.ZipFile("dev_clips.zip").extractall("dev_clips")
    man = glob.glob("dev_clips/**/manifest.csv", recursive=True)[0]
    root = os.path.dirname(man)
    for r in csv.DictReader(open(man, encoding="utf-8")):
        a, _ = librosa.load(os.path.join(root, r["audio"]), sr=16000)
        dev_rows.append({"audio": a.astype(np.float32), "text": r["ref_transcript"].strip()})
    random.shuffle(dev_rows)
    n_hold = max(1, len(dev_rows) // 5)
    dev_eval, dev_train = dev_rows[:n_hold], dev_rows[n_hold:]
    train_rows += dev_train * 5          # upsample: these teach the code-mixed spelling style
    print(len(dev_train), "dev clips added (x5),", len(dev_eval), "held out")
else:
    dev_eval = []
    print("No dev_clips.zip uploaded; training on IndicVoices only.")

NOISE_DIR = None
if os.path.exists("street_noise.zip"):
    zipfile.ZipFile("street_noise.zip").extractall("street_noise"); NOISE_DIR = "street_noise"
    print("Using recorded street noise from", NOISE_DIR)
""")

    md("## 3. Noise augmentation (traffic, crowd babble, phone mic, compression)")
    code(r"""
from audiomentations import (Compose, OneOf, AddGaussianSNR, AddBackgroundNoise, AddColorNoise,
                             BandPassFilter, Gain, Mp3Compression, ClippingDistortion)

babble_pool = [r["audio"] for r in random.sample(train_rows, min(400, len(train_rows)))]

def add_babble(x, snr_db, rng=random):
    # Crowd noise: 3-5 other speakers summed together, mixed in at the given SNR.
    n = np.zeros_like(x)
    for b in rng.sample(babble_pool, rng.randint(3, 5)):
        b = np.resize(b, len(x)); n += b / (np.abs(b).max() + 1e-6)
    p_x, p_n = (x ** 2).mean() + 1e-9, (n ** 2).mean() + 1e-9
    return x + n * np.sqrt(p_x / (p_n * 10 ** (snr_db / 10)))

def make_augment(with_mp3=True):
    noise_tf = [AddGaussianSNR(min_snr_db=5, max_snr_db=25, p=1.0),
                AddColorNoise(min_snr_db=3, max_snr_db=20, p=1.0)]
    if NOISE_DIR:
        noise_tf.append(AddBackgroundNoise(sounds_path=NOISE_DIR, min_snr_db=0, max_snr_db=15, p=1.0))
    tf = [Gain(min_gain_db=-8, max_gain_db=6, p=0.5), OneOf(noise_tf, p=1.0),
          BandPassFilter(min_center_freq=900, max_center_freq=1600, p=0.25),   # cheap phone mic
          ClippingDistortion(max_percentile_threshold=10, p=0.1)]
    if with_mp3:
        tf.append(Mp3Compression(min_bitrate=16, max_bitrate=48, p=1.0))
    return Compose(tf)

augment = make_augment(True)
try:      # MP3 compression needs an encoder backend; drop it rather than crash if missing
    augment(samples=np.random.randn(16000).astype(np.float32) * 0.1, sample_rate=16000)
    augment = make_augment(True); augment.transforms[-1].p = 0.2
except Exception as e:
    print("MP3 compression unavailable, skipping it:", e)
    augment = make_augment(False)

def corrupt(x, rng=random):
    if rng.random() < 0.35:
        x = add_babble(x, snr_db=rng.uniform(0, 15), rng=rng)
    return augment(samples=x, sample_rate=16000).astype(np.float32)
""")

    md("## 4. Model and processor")
    code(r"""
import torch
from transformers import (WhisperForConditionalGeneration, WhisperProcessor, WhisperTokenizerFast,
                          GenerationConfig)
processor = WhisperProcessor.from_pretrained(BASE_MODEL)
processor.tokenizer.set_prefix_tokens(language=LANGUAGE, task="transcribe")
model = WhisperForConditionalGeneration.from_pretrained(BASE_MODEL, torch_dtype=torch.float32).to("cuda")
# Older checkpoints carry stale generation settings; use the reference config so `language=` works.
model.generation_config = GenerationConfig.from_pretrained("openai/whisper-small")
model.generation_config.forced_decoder_ids = None
model.config.forced_decoder_ids = None
model.config.suppress_tokens = []
""")

    md("## 5. Baseline WER (before fine-tuning) on clean and noisy held-out audio")
    code(r"""
import re, unicodedata, jiwer

def norm(s):
    # strip punctuation by Unicode category; keeps Kannada vowel signs / virama intact
    s = unicodedata.normalize("NFC", s).lower()
    return " ".join("".join(" " if unicodedata.category(c)[0] in "PS" else c for c in s).split())

noisy_rng = random.Random(123)
eval_sets = {"heldout_clean": [(r["audio"], r["text"]) for r in eval_rows],
             "heldout_noisy": [(corrupt(r["audio"].copy(), noisy_rng), r["text"]) for r in eval_rows]}
if dev_eval:
    eval_sets["team_codemix_dev"] = [(r["audio"], r["text"]) for r in dev_eval]

@torch.no_grad()
def transcribe_batch(m, audios):
    feats = processor.feature_extractor(audios, sampling_rate=16000, return_tensors="pt").input_features
    with torch.autocast("cuda", dtype=torch.float16):
        out = m.generate(input_features=feats.to("cuda"), language=LANG_CODE, task="transcribe", max_new_tokens=225)
    return processor.tokenizer.batch_decode(out, skip_special_tokens=True)

def evaluate_model(m, tag):
    m.eval(); res = {}
    for name, pairs in eval_sets.items():
        hyps = []
        for i in range(0, len(pairs), 32):
            hyps += transcribe_batch(m, [a for a, _ in pairs[i:i+32]])
        refs = [norm(t) for _, t in pairs]; hyps = [norm(h) for h in hyps]
        keep = [(r, h) for r, h in zip(refs, hyps) if r]
        res[name] = {"wer": round(jiwer.wer([r for r, _ in keep], [h for _, h in keep]), 4),
                     "cer": round(jiwer.cer([r for r, _ in keep], [h for _, h in keep]), 4)}
        print(f"{tag:>10} | {name:<20} WER {res[name]['wer']:.3f}  CER {res[name]['cer']:.3f}")
    return res

before = evaluate_model(model, "before")
""")

    md("## 6. LoRA fine-tuning with on-the-fly noise (stops at TRAIN_MINUTES)")
    code(r"""
from dataclasses import dataclass
from datasets import Dataset
from peft import LoraConfig, get_peft_model
from transformers import Seq2SeqTrainer, Seq2SeqTrainingArguments, TrainerCallback

model = get_peft_model(model, LoraConfig(
    r=LORA_R, lora_alpha=2 * LORA_R, lora_dropout=0.05, bias="none",
    target_modules=["q_proj", "k_proj", "v_proj", "out_proj", "fc1", "fc2"]))
model.print_trainable_parameters()

train_ds = Dataset.from_list([{"idx": i} for i in range(len(train_rows))])

@dataclass
class NoisyCollator:
    def __call__(self, batch):
        audios, texts = [], []
        for b in batch:
            r = train_rows[b["idx"]]
            a = r["audio"].copy()
            audios.append(corrupt(a) if random.random() < NOISE_PROB else a)
            texts.append(r["text"])
        feats = processor.feature_extractor(audios, sampling_rate=16000, return_tensors="pt").input_features
        lab = processor.tokenizer(texts, return_tensors="pt", padding=True, truncation=True, max_length=225)
        labels = lab.input_ids.masked_fill(lab.attention_mask.ne(1), -100)
        if (labels[:, 0] == model.config.decoder_start_token_id).all():
            labels = labels[:, 1:]
        return {"input_features": feats, "labels": labels}

class TimeBudget(TrainerCallback):
    # Stop cleanly once TRAIN_MINUTES have passed, so the run never eats more GPU quota than planned.
    def on_train_begin(self, args, state, control, **kw):
        self.t0 = time.time()
    def on_step_end(self, args, state, control, **kw):
        if time.time() - self.t0 > TRAIN_MINUTES * 60:
            print(f"Time budget reached at step {state.global_step}; stopping.")
            control.should_training_stop = True
        return control

args = Seq2SeqTrainingArguments(
    output_dir=OUT, per_device_train_batch_size=BATCH, gradient_accumulation_steps=GRAD_ACCUM, learning_rate=LR, warmup_steps=100,
    lr_scheduler_type="constant_with_warmup", max_steps=MAX_STEPS, fp16=True, logging_steps=25,
    save_steps=200, save_total_limit=1, remove_unused_columns=False, label_names=["labels"],
    report_to="none", dataloader_num_workers=2, seed=SEED)
trainer = Seq2SeqTrainer(model=model, args=args, train_dataset=train_ds, data_collator=NoisyCollator(),
                         callbacks=[TimeBudget()])
trainer.train()
STEPS_DONE = trainer.state.global_step
""")

    md("## 7. Evaluate after fine-tuning")
    code(r"""
model = model.merge_and_unload()
after = evaluate_model(model, "after")
print("\n| eval set | WER before | WER after | CER before | CER after |\n|---|---|---|---|---|")
for k in before:
    print(f"| {k} | {before[k]['wer']} | {after[k]['wer']} | {before[k]['cer']} | {after[k]['cer']} |")
import json; json.dump({"before": before, "after": after, "base_model": BASE_MODEL, "n_train": len(train_rows),
                        "steps": STEPS_DONE, "lora_r": LORA_R}, open("finetune_metrics.json", "w"), indent=2)
""")

    md("## 8. Export for the VOXNOVA backend (CTranslate2 int8 for fast CPU inference)")
    code(r"""
import shutil
MERGED = OUT + "-merged"
model.save_pretrained(MERGED, safe_serialization=True)
processor.save_pretrained(MERGED)
WhisperTokenizerFast.from_pretrained(BASE_MODEL).save_pretrained(MERGED)   # faster-whisper needs tokenizer.json
!ct2-transformers-converter --model {MERGED} --output_dir {OUT}-ct2 --quantization int8 \
    --copy_files tokenizer.json preprocessor_config.json --force
shutil.copy("finetune_metrics.json", f"{OUT}-ct2/")
shutil.make_archive(f"{OUT}-ct2", "zip", f"{OUT}-ct2")
shutil.rmtree(MERGED, ignore_errors=True); shutil.rmtree(OUT, ignore_errors=True)   # keep the output small
print(f"{OUT}-ct2.zip", round(os.path.getsize(f"{OUT}-ct2.zip") / 1e6), "MB")
""" + (r"""
from IPython.display import FileLink
FileLink(f"{OUT}-ct2.zip")      # also in the Output tab of the saved version
""" if kaggle else r"""
from google.colab import files
files.download(f"{OUT}-ct2.zip")
"""))

    md(r"""
## 9. Use it in the app
1. Unzip `voxnova-whisper-kn-ct2.zip` into `backend/models/voxnova-whisper-kn-ct2/`.
2. In `backend/.env` set:
   ```
   ASR_PROVIDER=whisper
   WHISPER_MODEL=models/voxnova-whisper-kn-ct2
   WHISPER_LANGUAGE=kn
   ```
3. Restart the backend. `/api/health` should show the model path.
4. Compare all speech recognizers on your 1-hour test set:
   `python ..\eval\eval.py --asr whisper-base,whisper,sarvam --oracle`
""")

    meta = {"kernelspec": {"name": "python3", "display_name": "Python 3"}, "accelerator": "GPU"}
    if not kaggle:
        meta["colab"] = {"provenance": [], "gpuType": "T4"}
    return {"cells": cells, "metadata": meta, "nbformat": 4, "nbformat_minor": 4}


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    outputs = [("colab", "kn", "finetune_whisper_lora.ipynb"), ("kaggle", "kn", "finetune_whisper_lora_kaggle.ipynb"),
               ("kaggle", "te", "finetune_whisper_lora_kaggle_te.ipynb"), ("kaggle", "hi", "finetune_whisper_lora_kaggle_hi.ipynb")]
    for platform, lang, name in outputs:
        (here / name).write_text(json.dumps(build(platform, lang), indent=1, ensure_ascii=False), encoding="utf-8")
        print("wrote", here / name)
