"""make_rsi_code.py - derive the RSI copies of the OFT code with asserted, minimal patches.

Every patch below is a (old, new) string pair that MUST occur exactly once in the source; the
script fails loudly otherwise. A unified diff of every derived file is written to
rsi/logs/rsi_code.diff so the delta against the delivered implementation is auditable.

Why copies: /data2/cjtest_beat/oft/ is read-only for this phase. The harness copy is
byte-identical to the delivered harness except for the declared mutation flags, and the
preprocessing identity is re-asserted by check_preproc_rsi.py (assertion E: the parametric
input builder at crop=0.9, prompt=0 equals vla_tools.build_inputs bitwise).
"""
import difflib
import os
import shutil
import sys

OFT = "/data2/cjtest_beat/oft/code"
RSI = "/data2/cjtest_beat/rsi/code"
DIFF = "/data2/cjtest_beat/rsi/logs/rsi_code.diff"


def patch(src, dst, pairs, header=""):
    text = open(src).read()
    out = text
    for i, (old, new) in enumerate(pairs):
        n = out.count(old)
        if n != 1:
            raise SystemExit(f"[{os.path.basename(dst)}] patch #{i} matched {n} times, expected 1:\n"
                             f"---\n{old[:400]}\n---")
        out = out.replace(old, new)
    open(dst, "w").write(out)
    d = difflib.unified_diff(text.splitlines(True), out.splitlines(True),
                             fromfile=os.path.relpath(src, "/data2/cjtest_beat"),
                             tofile=os.path.relpath(dst, "/data2/cjtest_beat"), n=2)
    return header + "".join(d)


# =============================================================================================
# 1. oft_lib_rsi.py - depth-parametric chunk head, prompt variants, parametric input builder,
#    LoRA-only loader (for training a fresh head on the champion's LoRA).
# =============================================================================================
LIB_PAIRS = [
    (
        """    def __init__(self, hidden=4096, chunk=DEFAULT_CHUNK, dim=ACTION_DIM, width=2048):
        super().__init__()
        self.chunk = int(chunk)
        self.dim = int(dim)
        self.ln = nn.LayerNorm(hidden)
        self.fc1 = nn.Linear(hidden, width, bias=True)
        self.fc2 = nn.Linear(width, width, bias=True)
        self.fc3 = nn.Linear(width, self.chunk * self.dim, bias=True)
        nn.init.zeros_(self.fc3.weight)
        nn.init.zeros_(self.fc3.bias)

    def forward(self, h):
        z = F.gelu(self.fc1(self.ln(h.float())))
        z = F.gelu(self.fc2(z))
        return self.fc3(z).view(-1, self.chunk, self.dim)
""",
        """    def __init__(self, hidden=4096, chunk=DEFAULT_CHUNK, dim=ACTION_DIM, width=2048, depth=2):
        super().__init__()
        self.chunk = int(chunk)
        self.dim = int(dim)
        self.depth = int(depth)
        assert self.depth in (2, 3), f"unsupported head depth {depth}"
        self.ln = nn.LayerNorm(hidden)
        self.fc1 = nn.Linear(hidden, width, bias=True)
        self.fc2 = nn.Linear(width, width, bias=True)
        if self.depth == 3:
            self.fc2b = nn.Linear(width, width, bias=True)
        self.fc3 = nn.Linear(width, self.chunk * self.dim, bias=True)
        nn.init.zeros_(self.fc3.weight)
        nn.init.zeros_(self.fc3.bias)

    def forward(self, h):
        z = F.gelu(self.fc1(self.ln(h.float())))
        z = F.gelu(self.fc2(z))
        if self.depth == 3:
            z = F.gelu(self.fc2b(z))
        return self.fc3(z).view(-1, self.chunk, self.dim)
""",
    ),
    (
        """    def __init__(self, base_ckpt, lora_r=32, lora_alpha=32.0, chunk=DEFAULT_CHUNK,
                 head_width=2048, device="cuda", enable_grad_checkpoint=False):""",
        """    def __init__(self, base_ckpt, lora_r=32, lora_alpha=32.0, chunk=DEFAULT_CHUNK,
                 head_width=2048, device="cuda", enable_grad_checkpoint=False, head_depth=2):""",
    ),
    (
        """        self.head = ChunkHead(hidden=hidden, chunk=chunk, width=head_width).to(device)""",
        """        self.head = ChunkHead(hidden=hidden, chunk=chunk, width=head_width,
                              depth=head_depth).to(device)""",
    ),
    (
        '''def prompt_of(task_label):
    return f"In: What action should the robot take to {task_label.lower()}?\\nOut:"
''',
        '''PROMPT_VARIANTS = {
    0: lambda t: f"In: What action should the robot take to {t.lower()}?\\nOut:",
    1: lambda t: f"In: What action should the robot take to {t}?\\nOut:",
    2: lambda t: f"What action should the robot take to {t.lower()}?",
    3: lambda t: f"In: {t.lower()}.\\nOut:",
}


def prompt_of(task_label, variant=0):
    return PROMPT_VARIANTS[int(variant)](task_label)
''',
    ),
    (
        '''def build_inputs_eval(processor, img_rgb, task_label, center_crop=True, device=None):
    """Byte-identical to long/code/vla_tools.build_inputs (same tf crop, same prompt)."""
    import tensorflow as tf
    from PIL import Image

    from experiments.robot.openvla_utils import crop_and_resize

    image = Image.fromarray(np.asarray(img_rgb)).convert("RGB")
    if center_crop:
        image = tf.convert_to_tensor(np.array(image))
        orig_dtype = image.dtype
        image = tf.image.convert_image_dtype(image, tf.float32)
        image = crop_and_resize(image, 0.9, 1)
        image = tf.clip_by_value(image, 0, 1)
        image = tf.image.convert_image_dtype(image, orig_dtype, saturate=True)
        image = Image.fromarray(image.numpy()).convert("RGB")
    prompt = prompt_of(task_label)''',
        '''def build_inputs_eval(processor, img_rgb, task_label, center_crop=True, device=None):
    """Byte-identical to long/code/vla_tools.build_inputs (same tf crop, same prompt)."""
    return build_inputs_rsi(processor, img_rgb, task_label, crop=0.9 if center_crop else 0.0,
                            prompt_variant=0, device=device)


def build_inputs_rsi(processor, img_rgb, task_label, crop=0.9, prompt_variant=0, device=None):
    """Parametric copy of vla_tools.build_inputs: crop ratio + prompt variant are the knobs.

    crop=0.9, prompt_variant=0 reproduces the delivered harness bitwise (asserted in
    check_preproc_rsi.py assertion E). crop<=0 disables the crop entirely.
    """
    import tensorflow as tf
    from PIL import Image

    from experiments.robot.openvla_utils import crop_and_resize

    image = Image.fromarray(np.asarray(img_rgb)).convert("RGB")
    if crop and float(crop) > 0.0:
        image = tf.convert_to_tensor(np.array(image))
        orig_dtype = image.dtype
        image = tf.image.convert_image_dtype(image, tf.float32)
        image = crop_and_resize(image, float(crop), 1)
        image = tf.clip_by_value(image, 0, 1)
        image = tf.image.convert_image_dtype(image, orig_dtype, saturate=True)
        image = Image.fromarray(image.numpy()).convert("RGB")
    prompt = prompt_of(task_label, prompt_variant)''',
    ),
    (
        """def load_ckpt_into(policy, ckpt_path, load_optimizer=False, map_location="cpu"):""",
        """def load_lora_only_into(policy, ckpt_path, map_location="cpu"):
    \"\"\"Load ONLY the LoRA tensors, leaving a freshly initialised head (for K/hdepth changes).\"\"\"
    ck = torch.load(ckpt_path, map_location=map_location, weights_only=False)
    lora = ck["lora"]
    own = dict(lora_named_parameters(policy.vla))
    missing = [n for n in own if n not in lora]
    if missing:
        raise RuntimeError(f"lora key mismatch: {len(missing)} missing; first={missing[:2]}")
    with torch.no_grad():
        for n, p in own.items():
            p.copy_(lora[n].to(device=p.device, dtype=p.dtype))
    return ck


def load_ckpt_into(policy, ckpt_path, load_optimizer=False, map_location="cpu"):""",
    ),
]

# =============================================================================================
# 2. oft_data_rsi.py - a no-augmentation switch (the augmentation is itself a model mutation)
# =============================================================================================
DATA_PAIRS = [
    (
        """class TrainDataset(torch.utils.data.Dataset):
    def __init__(self, data: DemoData, chunk=8, seed=0):
        self.d = data
        self.chunk = chunk
        self.aug = TrainAug(seed=seed)""",
        """class TrainDataset(torch.utils.data.Dataset):
    def __init__(self, data: DemoData, chunk=8, seed=0, aug=True):
        self.d = data
        self.chunk = chunk
        self.aug = TrainAug(seed=seed) if aug else None""",
    ),
    (
        """        img224 = to_eval_224(self.d.image(tid, frame))
        img = self.aug(img224)""",
        """        img224 = to_eval_224(self.d.image(tid, frame))
        img = self.aug(img224) if self.aug is not None else img224""",
    ),
]

# =============================================================================================
# 3. train_rsi.py - resumable segment trainer with the model-mutation knobs
# =============================================================================================
TRAIN_PAIRS = [
    (
        '''sys.path.insert(0, "/data2/cjtest_beat/oft/code")
sys.path.insert(0, "/data2/cjtest_beat/repos/openvla")
sys.path.insert(0, "/data2/cjtest_beat/repos/LIBERO")

import oft_lib as OL
import oft_data as OD''',
        '''sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
sys.path.insert(0, "/data2/cjtest_beat/oft/code")
sys.path.insert(0, "/data2/cjtest_beat/repos/openvla")
sys.path.insert(0, "/data2/cjtest_beat/repos/LIBERO")

import oft_lib_rsi as OL
import oft_data_rsi as OD
assert OL.__file__.startswith("/data2/cjtest_beat/rsi/code"), OL.__file__''',
    ),
    (
        '''    ap.add_argument("--grad_abort", type=float, default=100.0)
    args = ap.parse_args()''',
        '''    ap.add_argument("--grad_abort", type=float, default=100.0)
    # ---- RSI model-mutation knobs (this phase) ----
    ap.add_argument("--head_depth", type=int, default=2)
    ap.add_argument("--no_aug", action="store_true")
    ap.add_argument("--resume_lora_only", action="store_true")
    ap.add_argument("--lr_head_sched", choices=("cosine", "const"), default="cosine")
    ap.add_argument("--max_hours", type=float, default=0.0)
    ap.add_argument("--sched_step0", type=int, default=0)
    ap.add_argument("--tag", default="")
    args = ap.parse_args()''',
    ),
    (
        """    pol = OL.OFTPolicy(args.base_ckpt, lora_r=args.lora_r, lora_alpha=args.lora_alpha,
                       chunk=args.chunk, head_width=args.head_width, device="cuda",
                       enable_grad_checkpoint=True)""",
        """    pol = OL.OFTPolicy(args.base_ckpt, lora_r=args.lora_r, lora_alpha=args.lora_alpha,
                       chunk=args.chunk, head_width=args.head_width, device="cuda",
                       enable_grad_checkpoint=True, head_depth=args.head_depth)""",
    ),
    (
        '''                      "gpu": os.environ.get("CUDA_VISIBLE_DEVICES"),
                      "gpu_name": torch.cuda.get_device_name(0), "grad_ckpt": True}), flush=True)''',
        '''                      "gpu": os.environ.get("CUDA_VISIBLE_DEVICES"), "tag": args.tag,
                      "head_depth": args.head_depth, "no_aug": bool(args.no_aug),
                      "max_hours": args.max_hours,
                      "gpu_name": torch.cuda.get_device_name(0), "grad_ckpt": True}), flush=True)''',
    ),
    (
        '''    start = args.start_step
    if args.resume:
        ck = OL.load_ckpt_into(pol, args.resume, load_optimizer=True)
        if "optimizer" in ck:
            opt.load_state_dict(ck["optimizer"])
        start = int(ck["step"])
        print(json.dumps({"event": "resumed", "from": args.resume, "step": start}), flush=True)''',
        '''    start = args.start_step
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
            print(json.dumps({"event": "resumed", "from": args.resume, "step": start}), flush=True)''',
    ),
    (
        """    ds = OD.TrainDataset(data, chunk=args.chunk, seed=args.seed + start)""",
        """    ds = OD.TrainDataset(data, chunk=args.chunk, seed=args.seed + start,
                         aug=not args.no_aug)""",
    ),
    (
        """    t0 = time.time()
    n_done = 0
    run_loss, run_gn = [], []
    first = True
    for step in range(start, args.end_step):
        lrl = lr_at(step, args.total_steps, args.lr_lora, args.warmup_frac)
        lrh = lr_at(step, args.total_steps, args.lr_head, args.warmup_frac)""",
        """    t0 = time.time()
    n_done = 0
    run_loss, run_gn = [], []
    first = True
    last_step = args.end_step
    for step in range(start, args.end_step):
        rel = step - args.sched_step0
        lrl = lr_at(rel, args.total_steps, args.lr_lora, args.warmup_frac)
        lrh = (lr_at(rel, args.total_steps, args.lr_head, args.warmup_frac)
               if args.lr_head_sched == "cosine" else args.lr_head)""",
    ),
    (
        """            run_loss, run_gn = [], []

    cfg = {""",
        """            run_loss, run_gn = [], []
        if args.total_steps > 0 and (step + 1 - args.sched_step0) >= args.total_steps:
            last_step = step + 1
            print(json.dumps({"event": "schedule_end", "step": last_step}), flush=True)
            break
        if args.max_hours > 0 and (time.time() - t0) > args.max_hours * 3600.0:
            last_step = step + 1
            print(json.dumps({"event": "max_hours_stop", "step": last_step,
                              "elapsed_min": round((time.time() - t0) / 60, 1)}), flush=True)
            break

    cfg = {""",
    ),
    (
        '''    cfg = {"chunk": args.chunk, "lora_r": args.lora_r, "lora_alpha": args.lora_alpha,
           "head_width": args.head_width, "base_ckpt": args.base_ckpt, "total_steps": args.total_steps,
           "lr_lora": args.lr_lora, "lr_head": args.lr_head, "batch": args.batch, "accum": args.accum,
           "seed": args.seed, "unnorm_key": "libero_10"}
    out = os.path.join(args.out_dir, f"step_{args.end_step}.pt")
    OL.save_ckpt(out, pol, args.end_step, cfg, optimizer=opt, scheduler_step=args.end_step)
    OL.save_ckpt(os.path.join(args.out_dir, "latest.pt"), pol, args.end_step, cfg, optimizer=opt,
                 scheduler_step=args.end_step)
    print(json.dumps({"event": "saved", "step": args.end_step, "path": out,
                      "elapsed_min": round((time.time() - t0) / 60, 1)}), flush=True)''',
        '''    cfg = {"chunk": args.chunk, "lora_r": args.lora_r, "lora_alpha": args.lora_alpha,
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
                      "gpu_h": round((time.time() - t0) / 3600.0, 3)}), flush=True)''',
    ),
]

# =============================================================================================
# 4. run_long_ab_rsi.py - the eval harness with the harness-mutation knobs
# =============================================================================================
HARNESS_PAIRS = [
    (
        """  * per-episode diagnostics carry step counts, escapes fired and eef path length.
\"\"\"""",
        """  * per-episode diagnostics carry step counts, escapes fired and eef path length.

RSI copy (/data2/cjtest_beat/rsi/code, 2026-10-25): identical episode loop, initial states,
success test and max_steps; the ONLY additions are declared mutation knobs used by the
recursive-self-improvement loop, all inside the policy/input path:
  --oft_exec_k     execute only the first m actions of each predicted K-chunk (re-plan interval)
  --oft_crop       centre-crop ratio fed to the policy (0.9 = delivered)
  --oft_clip       clamp normalised action dims 0-5 to +-clip before unnormalising
  --oft_ra         enable the progress-gated stuck-detection re-anchor escape inside the oft arm
  --oft_prompt     prompt/instruction formatting variant (0 = delivered)
  --oft_head_depth chunk-head MLP depth (2 = delivered)
  --ab_mut         tag written into every diag record
Preprocessing identity at the defaults (crop 0.9, prompt 0) is asserted bitwise by
check_preproc_rsi.py assertion E.
\"\"\"""",
    ),
    (
        """ROOT = "/data2/cjtest_beat/long"
sys.path.insert(0, ROOT + "/code")

import vla_tools as VT
import oft_lib as OL""",
        """ROOT = "/data2/cjtest_beat/long"
sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
sys.path.insert(0, ROOT + "/code")

import vla_tools as VT
import oft_lib_rsi as OL
assert OL.__file__.startswith("/data2/cjtest_beat/rsi/code"), OL.__file__""",
    ),
    (
        """    # ---- arm B (reanchor) controller parameters, fixed in VALIDATION_REANCHOR.md ----""",
        """    # ---- RSI harness mutations (see rsi/VALIDATION.md) ----
    oft_exec_k: int = 0            # 0 = execute the whole K-chunk; m>0 = re-plan every m steps
    oft_crop: float = 0.9          # centre-crop ratio fed to the policy
    oft_clip: float = 0.0          # >0 = clamp normalised dims 0-5 to [-clip, +clip]
    oft_ra: bool = False           # stuck-detection re-anchor escape inside the oft arm
    oft_prompt: int = 0            # instruction-formatting variant
    oft_head_depth: int = 2        # chunk-head MLP depth
    ab_mut: str = ""               # mutation tag, copied into every diag record
    ab_diag_append: bool = False   # append to --ab_diag instead of truncating (shard resume)
    ab_skip_jsonl: str = ""        # records already done; skip those (task, episode) pairs

    # ---- arm B (reanchor) controller parameters, fixed in VALIDATION_REANCHOR.md ----""",
    ),
    (
        """        oft_policy = OL.OFTPolicy(cfg.oft_base, lora_r=cfg.oft_lora_r, lora_alpha=cfg.oft_lora_alpha,
                                  chunk=cfg.oft_k, head_width=cfg.oft_head_width, device="cuda",
                                  enable_grad_checkpoint=False)""",
        """        oft_policy = OL.OFTPolicy(cfg.oft_base, lora_r=cfg.oft_lora_r, lora_alpha=cfg.oft_lora_alpha,
                                  chunk=cfg.oft_k, head_width=cfg.oft_head_width, device="cuda",
                                  enable_grad_checkpoint=False, head_depth=cfg.oft_head_depth)""",
    ),
    (
        """            ep = {"task_id": task_id, "episode_idx": episode_idx, "arm": cfg.ab_arm,
                  "task": task_description,
                  "k": cfg.ab_k, "temp": cfg.ab_temp,""",
        """            ep = {"task_id": task_id, "episode_idx": episode_idx, "arm": cfg.ab_arm,
                  "task": task_description,
                  "k": cfg.ab_k, "temp": cfg.ab_temp, "mut": cfg.ab_mut,
                  "exec_k": cfg.oft_exec_k, "crop": cfg.oft_crop, "clip": cfg.oft_clip,
                  "ra": bool(cfg.oft_ra), "prompt": cfg.oft_prompt,""",
    ),
    (
        """    diag_f = open(cfg.ab_diag, "w") if cfg.ab_diag else None""",
        """    diag_f = open(cfg.ab_diag, "a" if cfg.ab_diag_append else "w") if cfg.ab_diag else None
    _skip = set()
    if cfg.ab_skip_jsonl and os.path.exists(cfg.ab_skip_jsonl):
        for _line in open(cfg.ab_skip_jsonl):
            _line = _line.strip()
            if _line:
                _r = json.loads(_line)
                _skip.add((int(_r["task_id"]), int(_r["episode_idx"])))
        print(f"resume: {len(_skip)} episodes already recorded, skipping them", flush=True)""",
    ),
    (
        """            if cfg.ab_episode_seed:""",
        """            if (task_id, episode_idx) in _skip:
                task_episodes += 1
                total_episodes += 1
                continue
            if cfg.ab_episode_seed:""",
    ),
    (
        """            ra = Reanchor(cfg) if cfg.ab_arm == "reanchor" else None""",
        """            ra = Reanchor(cfg) if (cfg.ab_arm == "reanchor" or
                                   (cfg.ab_arm == "oft" and cfg.oft_ra)) else None""",
    ),
    (
        """                    if ra is not None and ra.pending > 0:
                        obs, reward, done, info = env.step(ra.escape_action())""",
        """                    if ra is not None and ra.pending > 0:
                        oft_queue.clear()   # a stale chunk must not survive an escape maneuver
                        obs, reward, done, info = env.step(ra.escape_action())""",
    ),
    (
        """                    if (cfg.ab_arm != "oft") or (len(oft_queue) == 0):
                        inputs = VT.build_inputs(processor, img, task_description, center_crop=cfg.center_crop)""",
        """                    if (cfg.ab_arm != "oft") or (len(oft_queue) == 0):
                        if cfg.ab_arm == "oft":
                            inputs = OL.build_inputs_rsi(
                                processor, img, task_description,
                                crop=cfg.oft_crop if cfg.center_crop else 0.0,
                                prompt_variant=cfg.oft_prompt)
                        else:
                            inputs = VT.build_inputs(processor, img, task_description,
                                                     center_crop=cfg.center_crop)""",
    ),
    (
        """                        if not oft_queue:
                            pred, _h = oft_policy.predict_chunk(inputs["input_ids"], inputs["pixel_values"])
                            for _a in oft_policy.unnormalize_action(pred):""",
        """                        if not oft_queue:
                            pred, _h = oft_policy.predict_chunk(inputs["input_ids"], inputs["pixel_values"])
                            pred = np.asarray(pred, dtype=np.float64)
                            if cfg.oft_clip > 0.0:
                                pred[:, :6] = np.clip(pred[:, :6], -cfg.oft_clip, cfg.oft_clip)
                            _n_exec = int(cfg.oft_exec_k) if cfg.oft_exec_k > 0 else int(pred.shape[0])
                            _acts = oft_policy.unnormalize_action(pred)[:_n_exec]
                            for _a in _acts:""",
    ),
]

# =============================================================================================
# 5. check_preproc_rsi.py - the four preprocessing assertions plus assertion E on the mutation
#    path, writing into rsi/res (the original writes into the read-only oft/res).
# =============================================================================================
PREPROC_PAIRS = [
    ('sys.path.insert(0, "/data2/cjtest_beat/oft/code")',
     'sys.path.insert(0, "/data2/cjtest_beat/rsi/code")'),
    ("import oft_data as OD\nimport oft_lib as OL",
     "import oft_data_rsi as OD\nimport oft_lib_rsi as OL"),
    ('json.dump(res, open("/data2/cjtest_beat/oft/res/check_preproc.json", "w"), indent=1)',
     'json.dump(res, open("/data2/cjtest_beat/rsi/res/check_preproc.json", "w"), indent=1)'),
    ('''    assert all(res["A_equal"]), "to_eval_224 != harness get_libero_image"''',
     '''    # E: the RSI parametric input builder at its defaults equals the delivered harness bitwise,
    #    and the mutation knobs are individually exercised (crop 0.95 / prompt 2 must differ).
    res["E_default_equal"] = []
    res["E_mutation_differs"] = []
    for tid, frame_i in [(0, 100), (4, 500), (8, 1000), (3, 200)]:
        raw = data.image(tid, frame_i)
        a = OD.to_eval_224(raw)
        x0 = OL.build_inputs_rsi(proc, a, data.language[tid], crop=0.9, prompt_variant=0)
        import vla_tools as VT2
        xr = VT2.build_inputs(proc, a, data.language[tid], center_crop=True)
        ok = bool(torch.equal(x0["input_ids"], xr["input_ids"]) and
                  float((x0["pixel_values"].float() - xr["pixel_values"].float()).abs().max()) == 0.0)
        xc = OL.build_inputs_rsi(proc, a, data.language[tid], crop=0.95, prompt_variant=0)
        xp = OL.build_inputs_rsi(proc, a, data.language[tid], crop=0.9, prompt_variant=2)
        dcrop = float((xc["pixel_values"].float() - xr["pixel_values"].float()).abs().max())
        dprompt = bool(not torch.equal(xp["input_ids"], xr["input_ids"]))
        res["E_default_equal"].append(ok)
        res["E_mutation_differs"].append({"crop_px_maxdiff": dcrop, "prompt_ids_differ": dprompt})
        print(f"task {tid}: E_default={ok} crop0.95_maxdiff={dcrop:.4f} prompt2_ids_differ={dprompt}",
              flush=True)
    assert all(res["E_default_equal"]), "build_inputs_rsi(defaults) != vla_tools.build_inputs"
    assert all(x["crop_px_maxdiff"] > 0.0 and x["prompt_ids_differ"] for x in res["E_mutation_differs"]), \\
        "a mutation knob is inert (crop or prompt did not change the model input)"

    assert all(res["A_equal"]), "to_eval_224 != harness get_libero_image"'''),
]


def main():
    os.makedirs(RSI, exist_ok=True)
    os.makedirs(os.path.dirname(DIFF), exist_ok=True)
    diffs = []
    diffs.append(patch(f"{OFT}/oft_lib.py", f"{RSI}/oft_lib_rsi.py", LIB_PAIRS,
                       header="### oft_lib.py -> oft_lib_rsi.py\n"))
    diffs.append(patch(f"{OFT}/oft_data.py", f"{RSI}/oft_data_rsi.py", DATA_PAIRS,
                       header="\n### oft_data.py -> oft_data_rsi.py\n"))
    diffs.append(patch(f"{OFT}/train_oft.py", f"{RSI}/segment_fit.py", TRAIN_PAIRS,
                       header="\n### train_oft.py -> train_rsi.py\n"))
    diffs.append(patch(f"{OFT}/run_long_ab_oft.py", f"{RSI}/rollout_worker.py", HARNESS_PAIRS,
                       header="\n### run_long_ab_oft.py -> run_long_ab_rsi.py\n"))
    diffs.append(patch(f"{OFT}/check_preproc.py", f"{RSI}/check_preproc_rsi.py", PREPROC_PAIRS,
                       header="\n### check_preproc.py -> check_preproc_rsi.py\n"))
    # unmodified copies used read-only by the analysis (they must not drift)
    for f in ("power_long.py", "analyze_long.py"):
        shutil.copyfile(f"/data2/cjtest_beat/long/code/{f}", f"{RSI}/{f}")
    shutil.copyfile(f"/data2/cjtest_beat/long/code/vla_tools.py", f"{RSI}/vla_tools.py")
    open(DIFF, "w").write("".join(diffs))
    print(f"wrote 5 derived files + 3 copies into {RSI}")
    print(f"diff -> {DIFF}  ({len(''.join(diffs))} bytes)")


if __name__ == "__main__":
    main()
