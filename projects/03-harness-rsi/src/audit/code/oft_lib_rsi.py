"""oft_lib.py - OpenVLA-OFT-style continuous-action policy.

Recipe implemented (arXiv 2502.19645, "Fine-Tuning Vision-Language-Action Models:
Optimizing Speed and Success"):
  * LoRA r=32 on the LLM attention + MLP projections; vision backbone, projector,
    embeddings and lm_head stay frozen.
  * continuous action head trained with an L1 loss, replacing the 256-bin
    autoregressive action-token decode.
  * action chunking: K future actions per forward pass, executed open-loop.

The discrete head is not used at all after loading; `lm_head` is never called.
"""
import json
import math
import os
import sys

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

ACTION_DIM = 7
DEFAULT_CHUNK = 8
IMAGE_TOKEN_LEN = 256


# --------------------------------------------------------------------------------------------
# HF registration (same four registrations as experiments/robot/openvla_utils.get_vla)
# --------------------------------------------------------------------------------------------
def register_openvla_hf():
    from transformers import AutoConfig, AutoImageProcessor, AutoModelForVision2Seq, AutoProcessor

    from prismatic.extern.hf.configuration_prismatic import OpenVLAConfig
    from prismatic.extern.hf.modeling_prismatic import OpenVLAForActionPrediction
    from prismatic.extern.hf.processing_prismatic import PrismaticImageProcessor, PrismaticProcessor

    AutoConfig.register("openvla", OpenVLAConfig)
    AutoImageProcessor.register(OpenVLAConfig, PrismaticImageProcessor)
    AutoProcessor.register(OpenVLAConfig, PrismaticProcessor)
    AutoModelForVision2Seq.register(OpenVLAConfig, OpenVLAForActionPrediction)


def load_base_vla(base_ckpt, device="cuda"):
    from transformers import AutoModelForVision2Seq

    register_openvla_hf()
    vla = AutoModelForVision2Seq.from_pretrained(
        base_ckpt,
        attn_implementation=os.environ.get("OPENVLA_ATTN_IMPL", "sdpa"),
        torch_dtype=torch.bfloat16,
        low_cpu_mem_usage=True,
        trust_remote_code=True,
    )
    stats_path = os.path.join(base_ckpt, "dataset_statistics.json")
    with open(stats_path) as f:
        vla.norm_stats = json.load(f)
    return vla.to(device)


def load_processor(base_ckpt):
    from transformers import AutoProcessor

    register_openvla_hf()
    return AutoProcessor.from_pretrained(base_ckpt, trust_remote_code=True)


# --------------------------------------------------------------------------------------------
# LoRA
# --------------------------------------------------------------------------------------------
class LoRALinear(nn.Module):
    """y = W x + (alpha/r) * B A x ; W frozen, A/B kept in fp32, cast per call."""

    def __init__(self, base: nn.Linear, r: int = 32, alpha: float = 32.0):
        super().__init__()
        self.base = base
        self.r = int(r)
        self.scaling = float(alpha) / float(r)
        for p in self.base.parameters():
            p.requires_grad = False
        w = base.weight
        dev = w.device
        self.lora_A = nn.Parameter(torch.empty(self.r, w.shape[1], dtype=torch.float32, device=dev))
        self.lora_B = nn.Parameter(torch.zeros(w.shape[0], self.r, dtype=torch.float32, device=dev))
        nn.init.kaiming_uniform_(self.lora_A, a=math.sqrt(5))

    def forward(self, x):
        out = self.base(x)
        A = self.lora_A.to(x.dtype)
        B = self.lora_B.to(x.dtype)
        return out + ((x @ A.t()) @ B.t()) * self.scaling

    def extra_repr(self):
        return f"in={self.base.in_features}, out={self.base.out_features}, r={self.r}, scale={self.scaling}"


LORA_TARGETS = ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj")


def inject_lora(vla, r=32, alpha=32.0):
    """Wrap every attention/MLP projection of every LLM layer. Returns the wrapped names."""
    layers = vla.language_model.model.layers
    names = []
    for i, layer in enumerate(layers):
        for nm in ("q_proj", "k_proj", "v_proj", "o_proj"):
            mod = getattr(layer.self_attn, nm, None)
            if mod is None:
                raise AttributeError(f"layer {i} self_attn.{nm} missing")
            setattr(layer.self_attn, nm, LoRALinear(mod, r=r, alpha=alpha))
            names.append(f"layers.{i}.self_attn.{nm}")
        for nm in ("gate_proj", "up_proj", "down_proj"):
            mod = getattr(layer.mlp, nm, None)
            if mod is None:
                raise AttributeError(f"layer {i} mlp.{nm} missing")
            setattr(layer.mlp, nm, LoRALinear(mod, r=r, alpha=alpha))
            names.append(f"layers.{i}.mlp.{nm}")
    return names


def lora_named_parameters(vla):
    return [(n, p) for n, p in vla.named_parameters() if "lora_" in n and p.requires_grad]


# --------------------------------------------------------------------------------------------
# L1 action-chunk head
# --------------------------------------------------------------------------------------------
class ChunkHead(nn.Module):
    """Single readout position -> K x 7 continuous actions. Trained with L1."""

    def __init__(self, hidden=4096, chunk=DEFAULT_CHUNK, dim=ACTION_DIM, width=2048, depth=2):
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

    def n_params(self):
        return sum(p.numel() for p in self.parameters())


# --------------------------------------------------------------------------------------------
# Policy wrapper
# --------------------------------------------------------------------------------------------
class OFTPolicy(nn.Module):
    def __init__(self, base_ckpt, lora_r=32, lora_alpha=32.0, chunk=DEFAULT_CHUNK,
                 head_width=2048, device="cuda", enable_grad_checkpoint=False, head_depth=2):
        super().__init__()
        self.vla = load_base_vla(base_ckpt, device=device)
        for p in self.vla.parameters():
            p.requires_grad = False
        self.lora_names = inject_lora(self.vla, r=lora_r, alpha=lora_alpha)
        self.vla = self.vla.to(device)  # no-op for existing params; places the new LoRA params
        hidden = self.vla.language_model.config.hidden_size
        self.head = ChunkHead(hidden=hidden, chunk=chunk, width=head_width,
                              depth=head_depth).to(device)
        self.chunk = int(chunk)
        self.device = device
        self.unnorm_key = None
        if enable_grad_checkpoint:
            self.vla.language_model.gradient_checkpointing_enable(
                gradient_checkpointing_kwargs={"use_reentrant": False})
            self.vla.language_model.config.use_cache = False
        self.vla.train(False)
        self.head.train(True)

    # ---- parameter groups ------------------------------------------------------------------
    def trainable_parameters(self):
        lora = [p for _, p in lora_named_parameters(self.vla)]
        head = list(self.head.parameters())
        return lora, head

    def n_trainable(self):
        lora, head = self.trainable_parameters()
        return sum(p.numel() for p in lora), sum(p.numel() for p in head)

    # ---- inference -------------------------------------------------------------------------
    @torch.inference_mode()
    def predict_chunk(self, input_ids, pixel_values, attention_mask=None):
        """-> (K, 7) float32 numpy, in the *normalized* action space."""
        if attention_mask is None:
            attention_mask = torch.ones_like(input_ids)
        out = self.vla(input_ids=input_ids, attention_mask=attention_mask,
                       pixel_values=pixel_values, output_hidden_states=True, use_cache=False)
        h = out.hidden_states[-1][:, -1, :]
        pred = self.head(h)
        return pred[0].float().cpu().numpy(), h

    def forward_train(self, input_ids, pixel_values, attention_mask=None):
        if attention_mask is None:
            attention_mask = torch.ones_like(input_ids)
        out = self.vla(input_ids=input_ids, attention_mask=attention_mask,
                       pixel_values=pixel_values, output_hidden_states=True, use_cache=False)
        h = out.hidden_states[-1][:, -1, :]
        return self.head(h)

    # ---- action normalization --------------------------------------------------------------
    def set_unnorm_key(self, key):
        assert key in self.vla.norm_stats, f"{key} not in {list(self.vla.norm_stats)}"
        self.unnorm_key = key
        st = self.vla.norm_stats[key]["action"]
        self.q01 = np.asarray(st["q01"], dtype=np.float64)
        self.q99 = np.asarray(st["q99"], dtype=np.float64)
        self.mask = np.asarray(st.get("mask", np.ones(ACTION_DIM, dtype=bool)), dtype=bool)

    def normalize_action(self, a_env):
        """env action (7,) -> network target (7,). dims 0-5: q01/q99 scaling; gripper: (1-a)/2."""
        a = np.asarray(a_env, dtype=np.float64).copy()
        out = np.empty_like(a)
        out[..., :6] = np.where(self.mask[:6], 2.0 * (a[..., :6] - self.q01[:6]) /
                                (self.q99[:6] - self.q01[:6]) - 1.0, a[..., :6])
        out[..., 6] = (1.0 - a[..., 6]) / 2.0
        return out

    def unnormalize_action(self, p):
        """network output (..., 7) -> env-convention action (..., 7).

        dims 0-5 are mapped back through the checkpoint's q01/q99; the gripper is left
        continuous in [0,1] because run_long_ab.py applies normalize_gripper_action +
        invert_gripper_action to every action it sends to env.step (policy 1 -> env -1 = open).
        """
        p = np.asarray(p, dtype=np.float64).copy()
        out = np.empty_like(p)
        out[..., :6] = np.where(self.mask[:6], 0.5 * (p[..., :6] + 1.0) *
                                (self.q99[:6] - self.q01[:6]) + self.q01[:6], p[..., :6])
        out[..., 6] = p[..., 6]
        return out


# --------------------------------------------------------------------------------------------
# input building (must match the eval harness exactly; vla_tools.build_inputs is the reference)
# --------------------------------------------------------------------------------------------
PROMPT_VARIANTS = {
    0: lambda t: f"In: What action should the robot take to {t.lower()}?\nOut:",
    1: lambda t: f"In: What action should the robot take to {t}?\nOut:",
    2: lambda t: f"What action should the robot take to {t.lower()}?",
    3: lambda t: f"In: {t.lower()}.\nOut:",
}


def prompt_of(task_label, variant=0):
    return PROMPT_VARIANTS[int(variant)](task_label)


def build_inputs_eval(processor, img_rgb, task_label, center_crop=True, device=None):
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
    prompt = prompt_of(task_label, prompt_variant)
    dev = device if device is not None else torch.device("cuda:0")
    return processor(prompt, image).to(dev, dtype=torch.bfloat16)


def task_text_inputs(processor, task_label, device=None):
    """Tokenize the prompt once per task using the same processor path (image replaced later)."""
    from PIL import Image

    dev = device if device is not None else torch.device("cuda:0")
    dummy = Image.fromarray(np.zeros((224, 224, 3), dtype=np.uint8))
    feats = processor(prompt_of(task_label), dummy)
    return feats["input_ids"].to(dev)


def image_pixel_values(processor, img_rgb, device=None):
    """Augmented 224x224 uint8 image -> (1, 6, 224, 224) bf16 pixel_values."""
    from PIL import Image

    dev = device if device is not None else torch.device("cuda:0")
    im = Image.fromarray(np.asarray(img_rgb)).convert("RGB")
    pv = processor.image_processor(im, return_tensors="pt")["pixel_values"]
    return pv.to(dev, dtype=torch.bfloat16)


# --------------------------------------------------------------------------------------------
# checkpoint io
# --------------------------------------------------------------------------------------------
def save_ckpt(path, policy, step, cfg, optimizer=None, scheduler_step=None):
    lora = {n: p.detach().float().cpu() for n, p in lora_named_parameters(policy.vla)}
    payload = {
        "step": int(step),
        "config": dict(cfg),
        "lora": lora,
        "head": {k: v.detach().float().cpu() for k, v in policy.head.state_dict().items()},
    }
    if optimizer is not None:
        payload["optimizer"] = optimizer.state_dict()
        payload["scheduler_step"] = int(scheduler_step or 0)
    tmp = path + ".tmp"
    torch.save(payload, tmp)
    os.replace(tmp, path)


def load_lora_only_into(policy, ckpt_path, map_location="cpu"):
    """Load ONLY the LoRA tensors, leaving a freshly initialised head (for K/hdepth changes)."""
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


def load_ckpt_into(policy, ckpt_path, load_optimizer=False, map_location="cpu"):
    ck = torch.load(ckpt_path, map_location=map_location, weights_only=False)
    lora = ck["lora"]
    own = dict(lora_named_parameters(policy.vla))
    missing = [n for n in own if n not in lora]
    extra = [n for n in lora if n not in own]
    if missing or extra:
        raise RuntimeError(f"lora key mismatch: {len(missing)} missing, {len(extra)} extra; "
                           f"first missing={missing[:2]}, first extra={extra[:2]}")
    with torch.no_grad():
        for n, p in own.items():
            p.copy_(lora[n].to(device=p.device, dtype=p.dtype))
    policy.head.load_state_dict({k: v.to(device=policy.head.fc1.weight.device,
                                        dtype=policy.head.fc1.weight.dtype)
                                 for k, v in ck["head"].items()})
    return ck