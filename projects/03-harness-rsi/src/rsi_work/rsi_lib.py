"""rsi_lib.py - shared plumbing for the RSI loop (policy, env, branching, admission).

All evaluation-side conventions are copied from the established OFT instrument
(/data2/cjtest_beat/oft/code/run_long_ab_oft.py): image path get_libero_image + lanczos 224,
gripper post-processing applied exactly once per action, chunk executed open loop, success = env
`done`. Nothing here changes those conventions.
"""
import hashlib
import json
import os
import sys

import numpy as np
import torch

sys.path.insert(0, "/data2/cjtest_method/rsi_loop/code")

import oft_lib as OL
import vla_tools as VT
from experiments.robot.libero.libero_utils import (
    get_libero_dummy_action,
    get_libero_env,
    get_libero_image,
)
from experiments.robot.robot_utils import (
    invert_gripper_action,
    normalize_gripper_action,
    set_seed_everywhere,
)

BASE_CKPT = "/data2/cjtest_beat/ckpt/openvla-7b-finetuned-libero-10"
CHUNK = 16
MAX_STEPS = 520
NUM_WAIT = 10
RESIZE = (224, 224)
SIGMA = 0.05          # corrective perturbation scale, normalised action units (dims 0-5)
M_BRANCH = 4          # corrective chunks per trigger


def proc_action(a):
    """The harness' action post-processing: applied exactly once, to every action."""
    a = normalize_gripper_action(np.asarray(a, dtype=np.float64).copy(), binarize=True)
    return np.asarray(invert_gripper_action(a), dtype=np.float64)


def smooth_noise(seed, chunk=CHUNK, sigma=SIGMA, dim=7):
    rng = np.random.default_rng(seed)
    raw = rng.standard_normal((chunk, dim))
    eps = np.zeros_like(raw)
    k = np.array([1.0, 3.0, 5.0, 3.0, 1.0]); k /= k.sum()
    for d in range(dim):
        eps[:, d] = np.convolve(raw[:, d], k, mode="same")
    eps = eps / max(1e-9, eps.std()) * sigma
    eps[:, 6] = 0.0   # never perturb the gripper channel (binarised downstream)
    return eps


class Runner:
    def __init__(self, ckpt, chunk=CHUNK, base=BASE_CKPT):
        self.pol = OL.OFTPolicy(base, lora_r=32, lora_alpha=32.0, chunk=chunk,
                                head_width=2048, device="cuda", enable_grad_checkpoint=False)
        OL.load_ckpt_into(self.pol, ckpt)
        self.pol.set_unnorm_key("libero_10")
        self.pol.eval()
        self.proc = OL.load_processor(base)
        self.chunk = chunk

    def act_chunk(self, obs, task_desc):
        """-> (env actions (K,7), normalised pred (K,7), eval image)"""
        img = get_libero_image(obs, RESIZE)
        inputs = VT.build_inputs(self.proc, img, task_desc, center_crop=True)
        pred, _ = self.pol.predict_chunk(inputs["input_ids"], inputs["pixel_values"])
        pred = np.asarray(pred, dtype=np.float64)
        env_acts = np.asarray(self.pol.unnormalize_action(pred), dtype=np.float64)
        return env_acts, pred, img

    def act_chunk_from_image(self, img, task_desc):
        inputs = VT.build_inputs(self.proc, img, task_desc, center_crop=True)
        pred, _ = self.pol.predict_chunk(inputs["input_ids"], inputs["pixel_values"])
        pred = np.asarray(pred, dtype=np.float64)
        env_acts = np.asarray(self.pol.unnormalize_action(pred), dtype=np.float64)
        return env_acts, pred


def restore(env, state, t):
    obs = env.set_init_state(state)
    try:
        env.env.timestep = int(t)
    except Exception:
        pass
    return obs


def run_branch(runner, env, task_desc, state, t0, first_norm_actions, max_t=None):
    """Execute `first_norm_actions` from a restored state, then continue greedily to outcome."""
    if max_t is None:
        max_t = MAX_STEPS + NUM_WAIT
    obs = restore(env, state, t0)
    t = int(t0)
    for a in np.asarray(first_norm_actions, dtype=np.float64):
        obs, reward, done, info = env.step(proc_action(a).tolist())
        t += 1
        if done:
            return True, t
        if t >= max_t:
            return False, t
    while t < max_t:
        env_acts, _, _ = runner.act_chunk(obs, task_desc)
        for a in env_acts:
            obs, reward, done, info = env.step(proc_action(a).tolist())
            t += 1
            if done:
                return True, t
            if t >= max_t:
                return False, t
    return False, t


def validity(norm_chunk):
    """The three validity criteria used by the earlier boundary-trigger study."""
    a = np.asarray(norm_chunk, dtype=np.float64)
    in_env = bool(np.all(np.abs(a[:, :6]) <= 1.5) and np.all(a[:, 6] >= -0.001) and np.all(a[:, 6] <= 1.001))
    nondeg = bool(a[:, :6].std(axis=0).max() > 1e-6)
    return bool(in_env and nondeg)


def trigger_seed(rnd, ep, boundary, m):
    h = hashlib.sha256(f"{rnd}-{ep}-{boundary}-{m}".encode()).hexdigest()
    return int(h[:8], 16)