"""train_rsi.py - retrain pi_0 on demonstrations + accumulated admitted corrections.

Same optimisation as the established OFT recipe (L1 on normalised action chunks, AdamW, LoRA r=32),
but each batch is 80% admitted corrections / 20% demonstrations and the run is short (default 2000
steps). Each round re-trains from the SAME pi_0 checkpoint: the only thing that changes between
rounds is the self-generated data, so a round-to-round gain is a data-scaling effect.
"""
import argparse
import glob
import json
import math
import os
import sys
import time

import numpy as np
import torch

sys.path.insert(0, "/data2/cjtest_method/rsi_loop/code")
import oft_data as OD
import oft_lib as OL


def lr_at(step, total, base, warmup_frac):
    warm = max(1, int(round(warmup_frac * total)))
    if step < warm:
        return base * (step + 1) / warm
    prog = (step - warm) / max(1, total - warm)
    return base * 0.5 * (1.0 + math.cos(math.pi * min(1.0, prog)))


def cfg_of(args, n_corr=0):
    return {"chunk": args.chunk, "lora_r": 32, "lora_alpha": 32.0, "head_width": 2048,
            "base_ckpt": args.base_ckpt, "init_ckpt": args.init_ckpt, "steps": args.steps,
            "lr_lora": args.lr_lora, "lr_head": args.lr_head, "batch": args.batch,
            "demo_frac": args.demo_frac, "seed": args.seed, "unnorm_key": "libero_10",
            "n_corrections": int(n_corr)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base_ckpt", default="/data2/cjtest_beat/ckpt/openvla-7b-finetuned-libero-10")
    ap.add_argument("--init_ckpt", required=True)
    ap.add_argument("--corr", required=True, help="glob of corrections npz")
    ap.add_argument("--data", default="/data2/cjtest_beat/oft/data/prepped")
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", type=int, default=2000)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--demo_frac", type=float, default=0.2)
    ap.add_argument("--chunk", type=int, default=16)
    ap.add_argument("--lr_lora", type=float, default=2e-4)
    ap.add_argument("--lr_head", type=float, default=1e-3)
    ap.add_argument("--warmup_frac", type=float, default=0.03)
    ap.add_argument("--grad_clip", type=float, default=1.0)
    ap.add_argument("--grad_abort", type=float, default=100.0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--save_every", type=int, default=500)
    args = ap.parse_args()

    torch.manual_seed(args.seed); np.random.seed(args.seed)
    os.makedirs(args.out, exist_ok=True)
    t0 = time.time()

    files = sorted(glob.glob(args.corr))
    imgs, acts, tids = [], [], []
    for f in files:
        z = np.load(f, allow_pickle=True)
        m = json.loads(str(z["meta"]))
        imgs.append(z["imgs"]); acts.append(z["acts"])
        tids.append(np.array([x["task"] for x in m], dtype=np.int64))
    assert imgs, "no corrections found"
    imgs = np.concatenate(imgs); acts = np.concatenate(acts); tids = np.concatenate(tids)
    print(json.dumps({"event": "corrections", "files": len(files), "n": int(len(imgs)),
                      "per_task": {int(k): int((tids == k).sum()) for k in range(10)}}), flush=True)

    data = OD.DemoData(args.data, chunk=args.chunk)
    proc = OL.load_processor(args.base_ckpt)
    pol = OL.OFTPolicy(args.base_ckpt, lora_r=32, lora_alpha=32.0, chunk=args.chunk,
                       head_width=2048, device="cuda", enable_grad_checkpoint=True)
    OL.load_ckpt_into(pol, args.init_ckpt)
    pol.set_unnorm_key("libero_10")
    lora_p, head_p = pol.trainable_parameters()
    opt = torch.optim.AdamW([{"params": lora_p, "lr": args.lr_lora},
                             {"params": head_p, "lr": args.lr_head}],
                            betas=(0.9, 0.95), weight_decay=0.0, eps=1e-8)

    ds = OD.TrainDataset(data, chunk=args.chunk, seed=args.seed)
    ndemo = max(1, int(round(args.batch * args.demo_frac)))
    demo_loader = torch.utils.data.DataLoader(ds, batch_size=ndemo, shuffle=True,
                                              num_workers=2, collate_fn=OD.collate,
                                              pin_memory=True, drop_last=True)
    demo_it = iter(demo_loader)
    ncorr = args.batch - ndemo
    pad_id = 0
    try:
        pad_id = int(proc.tokenizer.pad_token_id)
    except Exception:
        pass

    _np_ = proc.image_processor.tvf_normalize_params
    _m1 = torch.tensor(_np_[0]["mean"], dtype=torch.float32).view(1, 3, 1, 1)
    _s1 = torch.tensor(_np_[0]["std"], dtype=torch.float32).view(1, 3, 1, 1)
    _m2 = torch.tensor(_np_[1]["mean"], dtype=torch.float32).view(1, 3, 1, 1)
    _s2 = torch.tensor(_np_[1]["std"], dtype=torch.float32).view(1, 3, 1, 1)

    def to_pixel_values(x):
        t = torch.from_numpy(np.ascontiguousarray(x)).permute(0, 3, 1, 2).float().div_(255.0)
        return torch.cat([(t - _m1) / _s1, (t - _m2) / _s2], dim=1)

    def text_batch(labels):
        rows = [OL.task_text_inputs(proc, lab, device="cuda")[0] for lab in labels]
        L = max(int(r.shape[0]) for r in rows)
        ids = torch.full((len(rows), L), pad_id, dtype=torch.long, device="cuda")
        am = torch.zeros((len(rows), L), dtype=torch.long, device="cuda")
        for i, r in enumerate(rows):
            ids[i, :r.shape[0]] = r
            am[i, :r.shape[0]] = 1
        return ids, am

    pol.vla.train(); pol.vla.vision_backbone.eval(); pol.head.train()
    rng = np.random.default_rng(args.seed)
    run_loss = []
    for step in range(args.steps):
        lrl = lr_at(step, args.steps, args.lr_lora, args.warmup_frac)
        lrh = lr_at(step, args.steps, args.lr_head, args.warmup_frac)
        for g in opt.param_groups:
            g["lr"] = lrl if g is opt.param_groups[0] else lrh
        try:
            dimgs, dtgt, dmsk, dtid = next(demo_it)
        except StopIteration:
            demo_it = iter(demo_loader); dimgs, dtgt, dmsk, dtid = next(demo_it)
        idx = rng.integers(0, len(imgs), size=ncorr)
        cimgs = imgs[idx]
        ctgt = acts[idx].astype(np.float32)
        cmsk = np.ones((ncorr, args.chunk), dtype=np.float32)
        ctid = tids[idx]
        all_imgs = np.concatenate([cimgs, dimgs], axis=0)
        tgt = np.concatenate([ctgt, dtgt], axis=0).astype(np.float32)
        msk = np.concatenate([cmsk, dmsk], axis=0).astype(np.float32)
        labels = [data.language[int(t)] for t in ctid] + [data.language[int(dtid)]] * ndemo
        pv = to_pixel_values(all_imgs).to("cuda", dtype=torch.bfloat16, non_blocking=True)
        ids, am = text_batch(labels)
        tgt_t = torch.from_numpy(tgt).to("cuda", dtype=torch.float32)
        msk_t = torch.from_numpy(msk).to("cuda", dtype=torch.float32).unsqueeze(-1)
        pred = pol.forward_train(ids, pv, attention_mask=am)
        loss = ((pred - tgt_t).abs() * msk_t).sum() / (msk_t.sum() * 7.0)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        gn = torch.nn.utils.clip_grad_norm_(lora_p + head_p, args.grad_clip)
        opt.step()
        lv = float(loss); run_loss.append(lv)
        if not math.isfinite(lv):
            print(json.dumps({"event": "ABORT", "reason": "loss_not_finite", "step": step}), flush=True)
            sys.exit(9)
        if float(gn) > args.grad_abort:
            print(json.dumps({"event": "ABORT", "reason": "grad_explosion", "gn": float(gn), "step": step}), flush=True)
            sys.exit(9)
        if args.save_every > 0 and (step + 1) % args.save_every == 0 and (step + 1) < args.steps:
            sp = os.path.join(args.out, "step_%d.pt" % (step + 1))
            OL.save_ckpt(sp, pol, step + 1, cfg_of(args, len(imgs)))
            print(json.dumps({"event": "intermediate", "step": step + 1, "path": sp}), flush=True)
        if (step + 1) % 25 == 0:
            print(json.dumps({"event": "step", "step": step + 1, "loss": round(float(np.mean(run_loss)), 4),
                              "gn": round(float(gn), 3), "s": round(time.time() - t0, 1)}), flush=True)
            run_loss = []

    out = os.path.join(args.out, "step_%d.pt" % args.steps)
    OL.save_ckpt(out, pol, args.steps, cfg_of(args, len(imgs)))
    OL.save_ckpt(os.path.join(args.out, "latest.pt"), pol, args.steps, cfg_of(args, len(imgs)))
    print(json.dumps({"event": "saved", "path": out, "n_corrections": int(len(imgs)),
                      "min": round((time.time() - t0) / 60, 1)}), flush=True)


if __name__ == "__main__":
    main()