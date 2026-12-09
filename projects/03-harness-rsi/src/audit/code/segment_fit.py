"""train_oft.py - LoRA(r=32) + L1 continuous action-chunk head on OpenVLA-7B.

Trains K=8 future actions per forward pass with an L1 loss, LoRA on the LLM's attention+MLP
projections, cosine schedule with 3% warmup, grad-accumulation configurable, grad-norm logging.
Runs as a resumable segment: --start_step S --end_step E --total_steps N.

JSON log lines on stdout, one per log interval.
"""
import argparse
import json
import math
import os
import sys
import time

import numpy as np
import torch
from PIL import Image

sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
sys.path.insert(0, "/data2/cjtest_beat/oft/code")
sys.path.insert(0, "/data2/cjtest_beat/repos/openvla")
sys.path.insert(0, "/data2/cjtest_beat/repos/LIBERO")

import oft_lib_rsi as OL
import oft_data_rsi as OD
assert OL.__file__.startswith("/data2/cjtest_beat/rsi/code"), OL.__file__


def lr_at(step, total, base, warmup_frac):
    warm = max(1, int(round(warmup_frac * total)))
    if step < warm:
        return base * (step + 1) / warm
    prog = (step - warm) / max(1, total - warm)
    return base * 0.5 * (1.0 + math.cos(math.pi * min(1.0, prog)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base_ckpt", default="/data2/cjtest_beat/ckpt/openvla-7b-finetuned-libero-10")
    ap.add_argument("--data", default="/data2/cjtest_beat/oft/data/prepped")
    ap.add_argument("--out_dir", default="/data2/cjtest_beat/oft/ckpt")
    ap.add_argument("--start_step", type=int, default=0)
    ap.add_argument("--end_step", type=int, default=2000)
    ap.add_argument("--total_steps", type=int, default=8000)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--accum", type=int, default=1)
    ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("--lora_r", type=int, default=32)
    ap.add_argument("--lora_alpha", type=float, default=32.0)
    ap.add_argument("--head_width", type=int, default=2048)
    ap.add_argument("--lr_lora", type=float, default=2e-4)
    ap.add_argument("--lr_head", type=float, default=1e-3)
    ap.add_argument("--warmup_frac", type=float, default=0.03)
    ap.add_argument("--grad_clip", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--log_every", type=int, default=25)
    ap.add_argument("--resume", default="")
    ap.add_argument("--grad_abort", type=float, default=100.0)
    # ---- RSI model-mutation knobs (this phase) ----
    ap.add_argument("--head_depth", type=int, default=2)
    ap.add_argument("--no_aug", action="store_true")
    ap.add_argument("--resume_lora_only", action="store_true")
    ap.add_argument("--lr_head_sched", choices=("cosine", "const"), default="cosine")
    ap.add_argument("--max_hours", type=float, default=0.0)
    ap.add_argument("--sched_step0", type=int, default=0)
    ap.add_argument("--tag", default="")
    args = ap.parse_args()

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    os.makedirs(args.out_dir, exist_ok=True)

    t_load = time.time()
    data = OD.DemoData(args.data, chunk=args.chunk)
    proc = OL.load_processor(args.base_ckpt)
    pol = OL.OFTPolicy(args.base_ckpt, lora_r=args.lora_r, lora_alpha=args.lora_alpha,
                       chunk=args.chunk, head_width=args.head_width, device="cuda",
                       enable_grad_checkpoint=True, head_depth=args.head_depth)
    pol.set_unnorm_key("libero_10")
    lora_p, head_p = pol.trainable_parameters()
    opt = torch.optim.AdamW([{"params": lora_p, "lr": args.lr_lora},
                             {"params": head_p, "lr": args.lr_head}],
                            betas=(0.9, 0.95), weight_decay=0.0, eps=1e-8)
    print(json.dumps({"event": "setup", "load_s": round(time.time() - t_load, 1),
                      "train_frames": int(sum(len(v) for v in data.train_idx.values())),
                      "held_frames": int(sum(len(v) for v in data.held_idx.values())),
                      "n_frames_total": data.n_frames_total,
                      "lora_params": sum(p.numel() for p in lora_p),
                      "head_params": sum(p.numel() for p in head_p),
                      "batch": args.batch, "accum": args.accum, "chunk": args.chunk,
                      "lr_lora": args.lr_lora, "lr_head": args.lr_head,
                      "total_steps": args.total_steps, "start_step": args.start_step,
                      "end_step": args.end_step, "seed": args.seed,
                      "gpu": os.environ.get("CUDA_VISIBLE_DEVICES"), "tag": args.tag,
                      "head_depth": args.head_depth, "no_aug": bool(args.no_aug),
                      "max_hours": args.max_hours,
                      "gpu_name": torch.cuda.get_device_name(0), "grad_ckpt": True}), flush=True)

    start = args.start_step
    if args.resume:
        if args.resume_lora_only:
            ck = OL.load_lora_only_into(pol, args.resume)
            ck.pop("optimizer", None)  # a fresh head means the optimizer state is not reusable
            print(json.dumps({"event": "resumed_lora_only", "from": args.resume,
                              "start_step_arg": args.start_step,
                              "src_step": int(ck.get("step", -1))}), flush=True)
            start = args.start_step
        else:
            ck = OL.load_ckpt_into(pol, args.resume, load_optimizer=True)
            if "optimizer" in ck:
                opt.load_state_dict(ck["optimizer"])
            start = int(ck["step"])
            print(json.dumps({"event": "resumed", "from": args.resume, "step": start}), flush=True)

    # ---- data pipeline ---------------------------------------------------------------------
    ds = OD.TrainDataset(data, chunk=args.chunk, seed=args.seed + start,
                         aug=not args.no_aug)
    samp = OD.TaskBatchSampler(data, batch=args.batch, seed=args.seed + 1000 + start)
    loader = torch.utils.data.DataLoader(ds, batch_sampler=samp, num_workers=args.workers,
                                        collate_fn=OD.collate, pin_memory=True,
                                        persistent_workers=False, prefetch_factor=4)
    it = iter(loader)

    # exact fused-backbone normalization, read from the checkpoint's own image processor:
    # half 1 = DINOv2 (ImageNet mean/std), half 2 = SigLIP (0.5/0.5).
    _np_ = proc.image_processor.tvf_normalize_params
    _m1 = torch.tensor(_np_[0]["mean"], dtype=torch.float32).view(1, 3, 1, 1)
    _s1 = torch.tensor(_np_[0]["std"], dtype=torch.float32).view(1, 3, 1, 1)
    _m2 = torch.tensor(_np_[1]["mean"], dtype=torch.float32).view(1, 3, 1, 1)
    _s2 = torch.tensor(_np_[1]["std"], dtype=torch.float32).view(1, 3, 1, 1)
    print(json.dumps({"event": "norm_params", "m1": _np_[0]["mean"], "s1": _np_[0]["std"],
                      "m2": _np_[1]["mean"], "s2": _np_[1]["std"]}), flush=True)

    def to_pixel_values(imgs):
        t = torch.from_numpy(np.ascontiguousarray(imgs)).permute(0, 3, 1, 2).float().div_(255.0)
        return torch.cat([(t - _m1) / _s1, (t - _m2) / _s2], dim=1)

    pol.vla.train()
    pol.vla.vision_backbone.eval()
    pol.head.train()

    t0 = time.time()
    n_done = 0
    run_loss, run_gn = [], []
    first = True
    last_step = args.end_step
    for step in range(start, args.end_step):
        rel = step - args.sched_step0
        lrl = lr_at(rel, args.total_steps, args.lr_lora, args.warmup_frac)
        lrh = (lr_at(rel, args.total_steps, args.lr_head, args.warmup_frac)
               if args.lr_head_sched == "cosine" else args.lr_head)
        for g in opt.param_groups:
            g["lr"] = lrl if g is opt.param_groups[0] else lrh

        imgs, tgt, msk, tid = next(it)
        pv = to_pixel_values(imgs)
        if first:
            # assert the fast image path equals the checkpoint's own processor on one real batch
            ref = proc.image_processor([Image.fromarray(x) for x in imgs], return_tensors="pt")["pixel_values"]
            dmax = float((ref - pv).abs().max())
            print(json.dumps({"event": "pixel_path_check", "max_abs_diff": dmax}), flush=True)
            assert dmax < 1e-4, f"fast image path differs from processor: {dmax}"
            first = False
        pv = pv.to("cuda", dtype=torch.bfloat16, non_blocking=True)
        ids = OL.task_text_inputs(proc, data.language[tid], device="cuda").repeat(args.batch, 1)

        tgt_t = torch.from_numpy(pol.normalize_action(tgt)).to("cuda", dtype=torch.float32)
        msk_t = torch.from_numpy(msk).to("cuda", dtype=torch.float32).unsqueeze(-1)

        pred = pol.forward_train(ids, pv)
        loss = ((pred - tgt_t).abs() * msk_t).sum() / (msk_t.sum() * 7.0)
        (loss / args.accum).backward()
        if (step + 1) % args.accum == 0:
            gn = torch.nn.utils.clip_grad_norm_(lora_p + head_p, args.grad_clip)
            gnf = float(gn)
            opt.step()
            opt.zero_grad(set_to_none=True)
        else:
            gnf = float("nan")

        lv = float(loss)
        run_loss.append(lv)
        if gnf == gnf:
            run_gn.append(gnf)
        n_done += 1
        if not math.isfinite(lv):
            print(json.dumps({"event": "ABORT", "reason": "loss_not_finite", "step": step}), flush=True)
            sys.exit(9)
        if gnf == gnf and gnf > args.grad_abort:
            print(json.dumps({"event": "ABORT", "reason": "grad_explosion", "grad_norm": gnf,
                              "step": step}), flush=True)
            sys.exit(9)
        if (step + 1) % args.log_every == 0 or step == start:
            el = time.time() - t0
            sps = n_done * args.batch / el
            rem = (args.end_step - step - 1) * el / max(1, n_done)
            eta_h = rem / 3600.0
            print(json.dumps({"event": "step", "step": step + 1, "loss": round(float(np.mean(run_loss)), 4),
                              "grad_norm": None if not run_gn else round(float(np.mean(run_gn)), 3),
                              "lr_lora": round(lrl, 6), "lr_head": round(lrh, 6),
                              "sps": round(sps, 1), "eta_min": round(rem / 60, 1),
                              "vram_gb": round(torch.cuda.max_memory_allocated() / 1e9, 1)}), flush=True)
            run_loss, run_gn = [], []
        if args.total_steps > 0 and (step + 1 - args.sched_step0) >= args.total_steps:
            last_step = step + 1
            print(json.dumps({"event": "schedule_end", "step": last_step}), flush=True)
            break
        if args.max_hours > 0 and (time.time() - t0) > args.max_hours * 3600.0:
            last_step = step + 1
            print(json.dumps({"event": "max_hours_stop", "step": last_step,
                              "elapsed_min": round((time.time() - t0) / 60, 1)}), flush=True)
            break

    cfg = {"chunk": args.chunk, "lora_r": args.lora_r, "lora_alpha": args.lora_alpha,
           "head_width": args.head_width, "head_depth": args.head_depth,
           "base_ckpt": args.base_ckpt, "total_steps": args.total_steps,
           "lr_lora": args.lr_lora, "lr_head": args.lr_head, "batch": args.batch, "accum": args.accum,
           "seed": args.seed, "unnorm_key": "libero_10", "no_aug": bool(args.no_aug),
           "tag": args.tag, "init_lora": args.resume, "lr_head_sched": args.lr_head_sched}
    out = os.path.join(args.out_dir, f"{args.tag}step_{last_step}.pt")
    OL.save_ckpt(out, pol, last_step, cfg, optimizer=opt, scheduler_step=last_step)
    OL.save_ckpt(os.path.join(args.out_dir, f"{args.tag}latest.pt"), pol, last_step, cfg,
                 optimizer=opt, scheduler_step=last_step)
    print(json.dumps({"event": "saved", "step": last_step, "path": out, "tag": args.tag,
                      "elapsed_min": round((time.time() - t0) / 60, 1),
                      "gpu_h": round((time.time() - t0) / 3600.0, 3)}), flush=True)


if __name__ == "__main__":
    main()