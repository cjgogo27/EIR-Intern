"""agentB: test-time action-decode variants for OpenVLA. No retraining, released checkpoint only.

The action head is 7 autoregressive tokens. Token ids [V-256, V-1] are the legal action tokens;
de-tokenisation is `disc = clip(V - tok - 1, 0, 254)` into 255 uniform bin centres, so ids V-256
and V-255 both land in the top bin (the released code has a 256-vs-255 off-by-one and saturates).
The greedy decoder really does emit V-256 (31744) for saturated dimensions, so a 255-token mask
[V-255, V-1] is WRONG: it deletes the model's own peak and renormalises the tail. This module uses
the full 256-token range everywhere.

The released checkpoint's custom HF module also hard-codes batch size 1 in two assertions
(`prepare_inputs_for_generation` and the cached-generation branch of `forward`). Both are guards,
not algorithmic limits; `enable_batch_generation` replaces them with a wrapper that is only reached
when batch > 1 AND a KV cache is present, so the batch-1 path is delegated to the original method
and stays bit-identical.
"""
import sys

import numpy as np
import torch
from PIL import Image
from transformers import LogitsProcessor, LogitsProcessorList

DEVICE = torch.device("cuda:0")
N_ACTION_TOKENS = 256


# ----------------------------------------------------------------------------------------------
# logits recording / masking
# ----------------------------------------------------------------------------------------------
class ActionBinRecorder(LogitsProcessor):
    """Records the 256-way action-token posterior at every decode step (and optionally masks to it)."""

    def __init__(self, vocab_size, mask=False, keep=64, n_tokens=N_ACTION_TOKENS):
        self.V = int(vocab_size)
        self.n = int(n_tokens)
        self.lo = self.V - self.n              # first legal action token id
        self.mask = mask
        self.keep = keep
        self.dists = []                         # list over steps of (B, n) float32
        self.argmax_full = []                   # list over steps of (B,)

    def __call__(self, input_ids, scores):
        if len(self.dists) < self.keep:
            valid = scores[:, self.lo:self.V].float()
            self.dists.append(torch.softmax(valid, dim=-1).detach().cpu().numpy())
            self.argmax_full.append(torch.argmax(scores, dim=-1).detach().cpu().numpy())
        if not self.mask:
            return scores
        out = torch.full_like(scores, float("-inf"))
        out[:, self.lo:self.V] = scores[:, self.lo:self.V]
        return out


def action_value_vector(vla):
    """Bin-centre value of each of the 256 legal action tokens, in the model's own de-tokenisation."""
    nb = int(vla.bin_centers.shape[0])
    idx = np.clip(N_ACTION_TOKENS - 1 - np.arange(N_ACTION_TOKENS), 0, nb - 1)
    return np.asarray(vla.bin_centers, dtype=np.float64)[idx]


# ----------------------------------------------------------------------------------------------
# batch>1 generation support (inference plumbing only; no weight or numerics change)
# ----------------------------------------------------------------------------------------------
def _pifg_batch(self, input_ids=None, past_key_values=None, inputs_embeds=None,
                pixel_values=None, attention_mask=None, **kwargs):
    """Identical to the checkpoint's prepare_inputs_for_generation, minus the batch==1 guard."""
    if past_key_values is not None:
        input_ids = input_ids[:, -1:]
    if inputs_embeds is not None and past_key_values is None:
        model_inputs = {"input_embeds": inputs_embeds}
    else:
        model_inputs = {"input_ids": input_ids}
    model_inputs.update(
        {
            "attention_mask": attention_mask,
            "pixel_values": pixel_values,
            "past_key_values": past_key_values,
            "use_cache": kwargs.get("use_cache"),
        }
    )
    return model_inputs


def _make_batch_forward(model_cls):
    orig_fwd = model_cls.forward
    out_cls = getattr(sys.modules[model_cls.__module__], "PrismaticCausalLMOutputWithPast", None)

    def forward(self, input_ids=None, attention_mask=None, pixel_values=None, past_key_values=None,
                inputs_embeds=None, labels=None, use_cache=None, output_attentions=None,
                output_hidden_states=None, output_projector_features=None, return_dict=None, **kw):
        cached_multi = (
            input_ids is not None
            and input_ids.shape[1] == 1
            and past_key_values is not None
            and input_ids.shape[0] > 1
        )
        if cached_multi:
            lm = self.language_model(
                input_ids=input_ids, attention_mask=None, position_ids=None,
                past_key_values=past_key_values, inputs_embeds=None, labels=None,
                use_cache=use_cache, output_attentions=output_attentions,
                output_hidden_states=output_hidden_states, return_dict=True,
            )
            if out_cls is None:
                return lm
            return out_cls(
                logits=lm.logits, past_key_values=lm.past_key_values,
                hidden_states=lm.hidden_states, attentions=lm.attentions,
            )
        return orig_fwd(
            self, input_ids=input_ids, attention_mask=attention_mask, pixel_values=pixel_values,
            past_key_values=past_key_values, inputs_embeds=inputs_embeds, labels=labels,
            use_cache=use_cache, output_attentions=output_attentions,
            output_hidden_states=output_hidden_states, return_dict=return_dict, **kw,
        )

    return forward


def enable_batch_generation(vla):
    cls = type(vla)
    if getattr(cls, "_ab_batch_patched", False):
        return False
    cls.prepare_inputs_for_generation = _pifg_batch
    cls.forward = _make_batch_forward(cls)
    cls._ab_batch_patched = True
    return True


# ----------------------------------------------------------------------------------------------
# de-tokenisation (byte-identical maths to OpenVLAForActionPrediction.predict_action)
# ----------------------------------------------------------------------------------------------
def action_from_tokens(vla, tok, unnorm_key):
    tok = np.asarray(tok)
    nbin = int(vla.bin_centers.shape[0])
    disc = np.clip(vla.vocab_size - tok - 1, 0, nbin - 1)
    norm = np.asarray(vla.bin_centers)[disc]
    stats = vla.get_action_stats(unnorm_key)
    mask = np.asarray(stats.get("mask", np.ones_like(stats["q01"], dtype=bool)), dtype=bool)
    hi, lo = np.asarray(stats["q99"]), np.asarray(stats["q01"])
    return np.where(mask, 0.5 * (norm + 1.0) * (hi - lo) + lo, norm)


def bin_centers_of(vla):
    return np.asarray(vla.bin_centers, dtype=np.float64)


# ----------------------------------------------------------------------------------------------
# one decoder call -> K candidate actions
# ----------------------------------------------------------------------------------------------
def decode(vla, inputs, unnorm_key, k=1, temperature=1.0, do_sample=False, mask=True):
    """Returns dict(tok=(K,7), acts=(K,7), dists=[(K,256)]*7, argmax_full=[(K,)]*7)."""
    if k > 1:
        enable_batch_generation(vla)
    adim = int(vla.get_action_dim(unnorm_key))
    input_ids = inputs["input_ids"]
    if not torch.all(input_ids[:, -1] == 29871):
        input_ids = torch.cat(
            (input_ids, torch.tensor([[29871]], dtype=torch.long, device=input_ids.device)), dim=1
        )
    rec = ActionBinRecorder(vla.vocab_size, mask=mask)
    kw = dict(
        input_ids=input_ids,
        attention_mask=torch.ones_like(input_ids),
        pixel_values=inputs["pixel_values"],
        max_new_tokens=adim,
        do_sample=bool(do_sample),
        num_return_sequences=int(k),
        logits_processor=LogitsProcessorList([rec]),
    )
    if do_sample:
        kw.update(temperature=float(temperature), top_p=1.0, top_k=0)
    with torch.inference_mode():
        out = vla.generate(**kw)
    tok = out[:, -adim:].cpu().numpy()
    return {
        "tok": tok,
        "acts": action_from_tokens(vla, tok, unnorm_key),
        "dists": rec.dists,
        "argmax_full": rec.argmax_full,
    }


# ----------------------------------------------------------------------------------------------
# aggregation rules
# ----------------------------------------------------------------------------------------------
def agg_vote_mode(tok, tiebreak_row=0):
    """VOTE-style per-dimension majority vote over discrete bins. Ties -> tiebreak_row (greedy)."""
    tok = np.asarray(tok)
    K, D = tok.shape
    out = np.empty(D, dtype=tok.dtype)
    for d in range(D):
        vals, counts = np.unique(tok[:, d], return_counts=True)
        winners = vals[counts == counts.max()]
        if len(winners) == 1:
            out[d] = winners[0]
        elif tok[tiebreak_row, d] in winners:
            out[d] = tok[tiebreak_row, d]
        else:
            out[d] = winners.min()
    return out


def agg_medoid(acts, n_cont=6):
    """Sample minimising mean L2 distance to the others, on the 6 continuous dims."""
    a = np.asarray(acts)[:, :n_cont]
    K = a.shape[0]
    if K == 1:
        return 0
    d = np.sqrt(((a[:, None, :] - a[None, :, :]) ** 2).sum(-1))
    np.fill_diagonal(d, 0.0)
    return int(np.argmin(d.mean(axis=1)))


def agg_posterior_mean(dists, values):
    """Per-dimension expectation of the action-token posterior along the greedy path."""
    vals = np.empty(len(dists))
    for d, p in enumerate(dists):
        p = np.asarray(p)
        p = p[0] if p.ndim == 2 else p
        vals[d] = float((p * values).sum())
    return vals


# ----------------------------------------------------------------------------------------------
# observation preprocessing (identical to openvla_utils.get_vla_action)
# ----------------------------------------------------------------------------------------------
def build_inputs(processor, img_rgb, task_label, center_crop=True):
    import tensorflow as tf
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
    prompt = f"In: What action should the robot take to {task_label.lower()}?\nOut:"
    return processor(prompt, image).to(DEVICE, dtype=torch.bfloat16)


# ----------------------------------------------------------------------------------------------
# temporal exponential smoothing (arm B1; the T=1 specialisation, NOT ACT proper)
# ----------------------------------------------------------------------------------------------
class EMASmoother:
    def __init__(self, beta=0.7):
        self.beta = float(beta)
        self.state = None

    def reset(self):
        self.state = None

    def __call__(self, a):
        a = np.asarray(a, dtype=np.float64).copy()
        self.state = a if self.state is None else self.beta * self.state + (1.0 - self.beta) * a
        return self.state.copy()