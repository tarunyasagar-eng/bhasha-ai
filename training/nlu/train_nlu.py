"""Train the VOXNOVA joint intent + slot model and export it for CPU inference.

    python train_nlu.py --data data --out voxnova-nlu            # Kaggle GPU, MuRIL base
    python train_nlu.py --data data --base-model prajjwal1/bert-tiny --epochs 1 --limit 800   # smoke test

Model: a multilingual encoder (default google/muril-base-cased, Apache-2.0), plus a sentence-level
intent head on [CLS] and a word-level BIO slot head. Intent confidence is calibrated with temperature
scaling on the validation split. The export is ONNX with int8 dynamic quantisation, run in the
backend with onnxruntime + tokenizers (no PyTorch needed at inference).
"""
import argparse
import json
import math
import random
import shutil
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch
from torch import nn
from transformers import AutoModel, AutoTokenizer, get_linear_schedule_with_warmup


# ------------------------------------------------------------------ data

def load(path, limit=None):
    rows = [json.loads(l) for l in open(path, encoding="utf-8")]
    return rows[:limit] if limit else rows


class Encoded(torch.utils.data.Dataset):
    def __init__(self, rows, tok, intents, tags, max_len):
        self.items = []
        i2id, t2id = {x: i for i, x in enumerate(intents)}, {x: i for i, x in enumerate(tags)}
        for r in rows:
            enc = tok(r["words"], is_split_into_words=True, truncation=True, max_length=max_len)
            labels, prev = [], None
            for w in enc.word_ids():
                labels.append(-100 if w is None or w == prev else t2id[r["tags"][w]])
                prev = w
            self.items.append((enc["input_ids"], labels, i2id[r["intent"]]))

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        return self.items[i]


def collate(batch, pad_id):
    n = max(len(b[0]) for b in batch)
    ids = torch.full((len(batch), n), pad_id, dtype=torch.long)
    mask = torch.zeros((len(batch), n), dtype=torch.long)
    slot = torch.full((len(batch), n), -100, dtype=torch.long)
    for i, (x, y, _) in enumerate(batch):
        ids[i, :len(x)] = torch.tensor(x); mask[i, :len(x)] = 1; slot[i, :len(y)] = torch.tensor(y)
    return ids, mask, slot, torch.tensor([b[2] for b in batch])


# ------------------------------------------------------------------ model

class JointModel(nn.Module):
    def __init__(self, base, n_intents, n_tags, dropout=0.1):
        super().__init__()
        self.encoder = AutoModel.from_pretrained(base)
        h = self.encoder.config.hidden_size
        self.drop = nn.Dropout(dropout)
        self.intent_head = nn.Sequential(nn.Linear(h, h), nn.Tanh(), nn.Dropout(dropout), nn.Linear(h, n_intents))
        self.slot_head = nn.Linear(h, n_tags)

    def forward(self, input_ids, attention_mask):
        hs = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        return self.intent_head(self.drop(hs[:, 0])), self.slot_head(self.drop(hs))


# ------------------------------------------------------------------ metrics

def spans(tags):
    out, cur = set(), None
    for i, t in enumerate(tags + ["O"]):
        if cur and not (t.startswith("I-") and t[2:] == cur[0]):
            out.add((cur[0], cur[1], i)); cur = None
        if t.startswith("B-") or (t.startswith("I-") and cur is None):
            cur = (t[2:], i)
    return out


def score(rows, pred_intents, pred_tags):
    by_lang = defaultdict(lambda: [0, 0])
    tp = fp = fn = 0; exact = 0; per_slot = defaultdict(lambda: [0, 0, 0])
    for r, pi, pt in zip(rows, pred_intents, pred_tags):
        ok_i = pi == r["intent"]
        by_lang[r["lang"]][0] += ok_i; by_lang[r["lang"]][1] += 1
        g, p = spans(r["tags"]), spans(pt)
        tp += len(g & p); fp += len(p - g); fn += len(g - p)
        for s in g & p: per_slot[s[0]][0] += 1
        for s in p - g: per_slot[s[0]][1] += 1
        for s in g - p: per_slot[s[0]][2] += 1
        exact += ok_i and g == p
    prec = tp / (tp + fp) if tp + fp else 0.0; rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = lambda a, b, c: round(2 * a / (2 * a + b + c), 4) if a else 0.0
    return {"n": len(rows), "intent_accuracy": round(sum(v[0] for v in by_lang.values()) / len(rows), 4),
            "slot_f1": round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0,
            "exact_frame_accuracy": round(exact / len(rows), 4),
            "intent_accuracy_by_lang": {k: round(v[0] / v[1], 4) for k, v in sorted(by_lang.items())},
            "slot_f1_by_slot": {k: f1(*v) for k, v in sorted(per_slot.items())},
            "top_intent_confusions": Counter((r["intent"], p) for r, p in zip(rows, pred_intents)
                                             if r["intent"] != p).most_common(8)}


def word_tags(rows, slot_logits_list, ids_list, tok, tags):
    out = []
    for r, logits in zip(rows, slot_logits_list):
        enc = tok(r["words"], is_split_into_words=True, truncation=True, max_length=logits.shape[0])
        wt, prev = ["O"] * len(r["words"]), None
        for j, w in enumerate(enc.word_ids()):
            if w is not None and w != prev and j < logits.shape[0]:
                wt[w] = tags[int(logits[j].argmax())]
            prev = w
        out.append(wt)
    return out


@torch.no_grad()
def predict(model, ds, rows, tok, intents, tags, device, bs=128):
    model.eval(); il, sl = [], []
    for k in range(0, len(ds), bs):
        ids, mask, _, _ = collate([ds[i] for i in range(k, min(k + bs, len(ds)))], tok.pad_token_id)
        a, b = model(ids.to(device), mask.to(device))
        il.append(a.float().cpu()); sl += [b[i, :int(mask[i].sum())].float().cpu().numpy() for i in range(len(ids))]
    il = torch.cat(il)
    return il, [intents[i] for i in il.argmax(-1).tolist()], word_tags(rows, sl, None, tok, tags)


def fit_temperature(logits, labels):
    t = torch.nn.Parameter(torch.ones(1))
    opt = torch.optim.LBFGS([t], lr=0.05, max_iter=200)
    def closure():
        opt.zero_grad(); loss = nn.functional.cross_entropy(logits / t.clamp(min=0.05), labels); loss.backward(); return loss
    opt.step(closure)
    return float(t.clamp(min=0.05))


def ece(probs, labels, bins=10):
    conf, pred = probs.max(-1); acc = (pred == labels).float(); e = 0.0
    for b in range(bins):
        m = (conf > b / bins) & (conf <= (b + 1) / bins)
        if m.any():
            e += m.float().mean() * (conf[m].mean() - acc[m].mean()).abs()
    return round(float(e), 4)



# ------------------------------------------------------------------ ONNX export with a parity check

class _Export(nn.Module):
    def __init__(self, m): super().__init__(); self.m = m
    def forward(self, input_ids, attention_mask): return self.m(input_ids, attention_mask)


def _set_attn(model, impl):
    enc = model.encoder
    try:
        enc.set_attn_implementation(impl)
    except Exception:
        enc.config._attn_implementation = impl


def onnx_export(model, tok, path, method):
    """method: 'eager' | 'sdpa' (TorchScript exporter) | 'dynamo' (torch.export exporter)."""
    import onnx
    model.eval()
    _set_attn(model, "sdpa" if method == "sdpa" else "eager")
    sample = tok(["Majestic", "inda", "Whitefield", "ge", "ticket", "beku"], is_split_into_words=True,
                 return_tensors="pt")
    args = (sample["input_ids"], sample["attention_mask"])
    kw = dict(input_names=["input_ids", "attention_mask"], output_names=["intent_logits", "slot_logits"],
              dynamic_axes={"input_ids": {0: "b", 1: "s"}, "attention_mask": {0: "b", 1: "s"},
                            "intent_logits": {0: "b"}, "slot_logits": {0: "b", 1: "s"}}, opset_version=17)
    if method == "dynamo":
        torch.onnx.export(_Export(model), args, str(path), dynamo=True, **kw)
    else:
        try:
            torch.onnx.export(_Export(model), args, str(path), dynamo=False, **kw)
        except TypeError:
            torch.onnx.export(_Export(model), args, str(path), **kw)
    m = onnx.load(str(path))                         # fold any external-data file into one .onnx
    for extra in Path(path).parent.glob(Path(path).name + "*.data"):
        extra.unlink()
    onnx.save(m, str(path))


def onnx_parity(model, tok, path, rows, max_len, n=150):
    """Max |logit difference| between PyTorch and ONNX Runtime on real sentences of varied length."""
    import onnxruntime as ort
    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    model.eval(); worst = 0.0
    with torch.no_grad():
        for r in rows[:n]:
            enc = tok(r["words"], is_split_into_words=True, truncation=True, max_length=max_len, return_tensors="pt")
            ti, ts = model(enc["input_ids"], enc["attention_mask"])
            oi, os_ = sess.run(None, {"input_ids": enc["input_ids"].numpy().astype(np.int64),
                                      "attention_mask": enc["attention_mask"].numpy().astype(np.int64)})
            worst = max(worst, float(np.abs(ti.numpy() - oi).max()), float(np.abs(ts.numpy() - os_).max()))
    return worst


def pick_export_method(model, tok, rows, max_len, workdir):
    """Try exporters until one reproduces PyTorch exactly (a broken trace silently gives garbage)."""
    import copy
    m = copy.deepcopy(model).cpu().float().eval()
    for method in ("eager", "dynamo", "sdpa"):
        p = Path(workdir) / f"_probe_{method}.onnx"
        try:
            onnx_export(m, tok, p, method)
            diff = onnx_parity(m, tok, p, rows, max_len, n=60)
            print(f"export method {method}: max |diff| = {diff:.2e}", flush=True)
            if diff < 1e-2:
                return method
        except Exception as e:
            print(f"export method {method} failed: {type(e).__name__}: {str(e)[:200]}", flush=True)
        finally:
            p.unlink(missing_ok=True)
    print("WARNING: no exporter matched PyTorch; weights will be saved for a local export.", flush=True)
    return None


# ------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="voxnova-nlu")
    ap.add_argument("--base-model", default="google/muril-base-cased")
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=4e-5)
    ap.add_argument("--head-lr", type=float, default=1e-3)
    ap.add_argument("--max-len", type=int, default=64)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    random.seed(a.seed); np.random.seed(a.seed); torch.manual_seed(a.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print("device:", device, torch.cuda.get_device_name(0) if device == "cuda" else "")

    labels = json.load(open(Path(a.data) / "labels.json", encoding="utf-8"))
    intents, tags = labels["intents"], labels["tags"]
    tok = AutoTokenizer.from_pretrained(a.base_model, use_fast=True)
    rows = {s: load(Path(a.data) / f"{s}.jsonl", a.limit) for s in ("train", "val", "test")}
    ds = {s: Encoded(r, tok, intents, tags, a.max_len) for s, r in rows.items()}
    print({s: len(d) for s, d in ds.items()})

    model = JointModel(a.base_model, len(intents), len(tags)).to(device)
    import onnx, onnxruntime, transformers
    print("torch", torch.__version__, "| transformers", transformers.__version__, "| onnx", onnx.__version__,
          "| onnxruntime", onnxruntime.__version__, flush=True)
    export_method = pick_export_method(model, tok, rows["test"], a.max_len, ".")   # checked before training
    dl = torch.utils.data.DataLoader(ds["train"], batch_size=a.batch, shuffle=True,
                                     collate_fn=lambda b: collate(b, tok.pad_token_id))
    enc_params = list(model.encoder.parameters())
    head_params = [p for n, p in model.named_parameters() if not n.startswith("encoder.")]
    opt = torch.optim.AdamW([{"params": enc_params, "lr": a.lr}, {"params": head_params, "lr": a.head_lr}],
                            weight_decay=0.01)
    steps = len(dl) * a.epochs
    sched = get_linear_schedule_with_warmup(opt, int(0.06 * steps), steps)
    use_amp = device == "cuda"
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    ce = nn.CrossEntropyLoss(ignore_index=-100)
    best, best_state = -1, None
    t0 = time.time()
    for ep in range(a.epochs):
        model.train(); tot = 0
        for k, (ids, mask, slot, intent) in enumerate(dl):
            ids, mask, slot, intent = ids.to(device), mask.to(device), slot.to(device), intent.to(device)
            with torch.autocast(device_type=device, dtype=torch.float16, enabled=use_amp):
                il, sl = model(ids, mask)
                loss = ce(il.float(), intent) + ce(sl.float().reshape(-1, len(tags)), slot.reshape(-1))
            opt.zero_grad(); scaler.scale(loss).backward(); scaler.unscale_(opt)
            nn.utils.clip_grad_norm_(model.parameters(), 1.0); scaler.step(opt); scaler.update(); sched.step()
            tot += loss.item()
            if k % 200 == 0:
                print(f"epoch {ep + 1} step {k}/{len(dl)} loss {loss.item():.4f} ({time.time() - t0:.0f}s)", flush=True)
        _, pi, pt = predict(model, ds["val"], rows["val"], tok, intents, tags, device)
        m = score(rows["val"], pi, pt)
        print(f"epoch {ep + 1}: train loss {tot / len(dl):.4f} | val intent {m['intent_accuracy']} slot F1 {m['slot_f1']} "
              f"exact {m['exact_frame_accuracy']}", flush=True)
        if m["exact_frame_accuracy"] > best:
            best = m["exact_frame_accuracy"]; best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state); model.to(device)

    # calibration + held-out test
    val_logits, _, _ = predict(model, ds["val"], rows["val"], tok, intents, tags, device)
    y_val = torch.tensor([intents.index(r["intent"]) for r in rows["val"]])
    T = fit_temperature(val_logits, y_val)
    test_logits, pi, pt = predict(model, ds["test"], rows["test"], tok, intents, tags, device)
    y_test = torch.tensor([intents.index(r["intent"]) for r in rows["test"]])
    test_metrics = score(rows["test"], pi, pt)
    test_metrics["intent_ece_raw"] = ece(test_logits.softmax(-1), y_test)
    test_metrics["intent_ece_calibrated"] = ece((test_logits / T).softmax(-1), y_test)
    print("TEST (held-out templates & places):", json.dumps(test_metrics, indent=1, ensure_ascii=False))

    # ------------------------------------------------ export: ONNX, then the smallest int8 that keeps accuracy
    out = Path(a.out); shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True)
    model.eval().cpu().float()
    torch.save(model.state_dict(), f"{a.out}-weights.pt")          # kept in the run output, outside the zip
    tok.save_pretrained(out / "_tok")
    shutil.copy(out / "_tok" / "tokenizer.json", out / "tokenizer.json"); shutil.rmtree(out / "_tok")
    import onnxruntime as ort
    from onnxruntime.quantization import QuantType, quantize_dynamic

    def onnx_eval(path, eval_rows):
        sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        oi, ot, lat = [], [], []
        for r in eval_rows:
            enc = tok(r["words"], is_split_into_words=True, truncation=True, max_length=a.max_len, return_tensors="np")
            s0 = time.perf_counter()
            il, sl = sess.run(None, {"input_ids": enc["input_ids"].astype(np.int64),
                                     "attention_mask": enc["attention_mask"].astype(np.int64)})
            lat.append((time.perf_counter() - s0) * 1000)
            oi.append(intents[int(il[0].argmax())])
            ot.append(word_tags([r], [sl[0]], None, tok, tags)[0])
        m = score(eval_rows, oi, ot); m["cpu_latency_ms_p50"] = round(float(np.median(lat)), 2)
        return m

    fp32 = Path(f"{a.out}-fp32.onnx")                               # kept in the run output, outside the zip
    shipped, onnx_metrics = None, None
    methods = [export_method] if export_method else []
    methods += [x for x in ("eager", "dynamo", "sdpa") if x not in methods]
    for method in methods:
        try:
            onnx_export(model, tok, fp32, method)
            diff = onnx_parity(model, tok, fp32, rows["test"], a.max_len)
        except Exception as e:
            print(f"export {method} failed: {e}"); continue
        print(f"fp32 ONNX ({method}) vs PyTorch: max |diff| = {diff:.2e}", flush=True)
        if diff < 1e-2:
            break
    else:
        raise SystemExit("ONNX export does not match PyTorch; weights saved to " + f"{a.out}-weights.pt")

    sub = rows["test"][:1500]
    ref = onnx_eval(fp32, sub)
    print("fp32 ONNX (1500 test rows):", {k: ref[k] for k in ("intent_accuracy", "slot_f1", "exact_frame_accuracy")})
    def weight_only_4bit(src, dst):
        # 4-bit weights, fp32 activations: keeps accuracy where dynamic int8 (which also quantises activations) lost ~8 points
        import onnx
        from onnxruntime.quantization.matmul_nbits_quantizer import MatMulNBitsQuantizer
        q = MatMulNBitsQuantizer(onnx.load(str(src)), bits=4, block_size=32, is_symmetric=True)
        q.process(); q.model.save_model_to_file(str(dst), use_external_data_format=False)

    variants = [("4-bit weight-only (MatMulNBits, block 32)", None),
                ("int8 MatMul+Gather per-channel", ["MatMul", "Gather"]), ("int8 MatMul per-channel", ["MatMul"])]
    for name, ops in variants:
        cand = out / "model.onnx"
        try:
            if ops is None:
                weight_only_4bit(fp32, cand)
            else:
                quantize_dynamic(str(fp32), str(cand), weight_type=QuantType.QInt8, per_channel=True, op_types_to_quantize=ops)
        except Exception as e:
            print(f"{name} failed: {e}"); continue
        m = onnx_eval(cand, sub)
        print(f"{name}: intent {m['intent_accuracy']} slot F1 {m['slot_f1']} exact {m['exact_frame_accuracy']} "
              f"({cand.stat().st_size / 1e6:.0f} MB)", flush=True)
        if m["exact_frame_accuracy"] >= ref["exact_frame_accuracy"] - 0.01 and m["intent_accuracy"] >= ref["intent_accuracy"] - 0.01:
            shipped = name; break
    if not shipped:
        shipped = "fp32"; shutil.copy(fp32, out / "model.onnx")
    onnx_metrics = onnx_eval(out / "model.onnx", rows["test"])      # what the backend will actually run
    onnx_metrics["format"] = shipped
    print(f"SHIPPED {shipped} on full test:", {k: onnx_metrics[k] for k in
          ("intent_accuracy", "slot_f1", "exact_frame_accuracy", "cpu_latency_ms_p50")}, flush=True)

    cfg = {"intents": intents, "tags": tags, "temperature": T, "max_len": a.max_len, "base_model": a.base_model,
           "epochs": a.epochs, "train_size": len(rows["train"]), "test_metrics_torch": test_metrics,
           "test_metrics_onnx_int8": onnx_metrics, "onnx_format": onnx_metrics["format"], "trained_seconds": round(time.time() - t0)}
    (out / "config.json").write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding="utf-8")
    shutil.make_archive(str(out), "zip", out)
    print(f"Saved {out}.zip ({sum(f.stat().st_size for f in out.iterdir()) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
