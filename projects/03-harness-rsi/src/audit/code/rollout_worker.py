"""run_long_ab.py - the ONE harness for the whole LIBERO-Long experiment.

Derived from /data2/cjtest_beat/agentB/run_libero_eval_ab.py, which is itself
experiments/robot/libero/run_libero_eval_shard.py (official run_libero_eval.py + 5 lines of
task sharding) with the action-decode step replaced. The per-episode loop, environment,
success test, initial states, max_steps (520 for libero_10) and log format are untouched.

Every arm in /data2/cjtest_beat/long/ is produced by THIS file, so the comparator and the
interventions differ only inside the decode step / step controller.

Arms
  base      greedy argmax                                   (the reproduced baseline)
  vote      K temperature samples + per-dim majority vote    (arm A, VOTE K=4 tau=1.0)
  reanchor  greedy + progress-gated stuck detection -> escape maneuver -> resume  (arm B)

Additions vs agentB's file, all outside the policy:
  * `reanchor` arm + a small controller state machine (no model change).
  * `--ab_save_videos False` default: video encoding is not part of the measured quantity and
    costs seconds per 520-step episode. Declared as a deviation from upstream in RESULTS.md.
  * per-episode diagnostics carry step counts, escapes fired and eef path length.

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
"""
import json
import os
import sys
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Union

import draccus
import numpy as np
import torch
import tqdm
from libero.libero import benchmark

import wandb

ROOT = "/data2/cjtest_beat/long"
sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
sys.path.insert(0, ROOT + "/code")

import vla_tools as VT
import oft_lib_rsi as OL
assert OL.__file__.startswith("/data2/cjtest_beat/rsi/code"), OL.__file__
from experiments.robot.libero.libero_utils import (
    get_libero_dummy_action,
    get_libero_env,
    get_libero_image,
    quat2axisangle,
    save_rollout_video,
)
from experiments.robot.openvla_utils import get_processor
from experiments.robot.robot_utils import (
    DATE_TIME,
    get_image_resize_size,
    get_model,
    invert_gripper_action,
    normalize_gripper_action,
    set_seed_everywhere,
)

ARMS = ("base", "vote", "reanchor", "pmd", "gvote", "oft")


@dataclass
class GenerateConfig:
    model_family: str = "openvla"
    pretrained_checkpoint: Union[str, Path] = ""
    load_in_8bit: bool = False
    load_in_4bit: bool = False
    center_crop: bool = True

    task_suite_name: str = "libero_10"
    num_steps_wait: int = 10
    num_trials_per_task: int = 50
    task_start: int = 0
    task_end: int = 999

    # ---- test-time arms ----
    ab_arm: str = "base"
    ab_k: int = 4
    ab_temp: float = 1.0
    ab_beta: float = 0.7
    ab_diag: str = ""
    ab_episode_seed: bool = True
    ab_ep_start: int = 0
    ab_save_videos: bool = False

    # ---- arm C (gvote): margin-gated vote, added after arm A died (see VALIDATION_GVOTE.md) ----
    gv_margin: float = 0.75    # mean per-dim modal frequency below which the vote is NOT used

    # ---- arm D (oft): continuous L1 action-chunk policy (LoRA r=32 + chunk head) ----
    oft_ckpt: str = ""                       # {lora, head} checkpoint written by train_oft.py
    oft_base: str = "/data2/cjtest_beat/ckpt/openvla-7b-finetuned-libero-10"
    oft_k: int = 8
    oft_lora_r: int = 32
    oft_lora_alpha: float = 32.0
    oft_head_width: int = 2048

    # ---- RSI harness mutations (see rsi/VALIDATION.md) ----
    oft_exec_k: int = 0            # 0 = execute the whole K-chunk; m>0 = re-plan every m steps
    oft_crop: float = 0.9          # centre-crop ratio fed to the policy
    oft_clip: float = 0.0          # >0 = clamp normalised dims 0-5 to [-clip, +clip]
    oft_ra: bool = False           # stuck-detection re-anchor escape inside the oft arm
    oft_prompt: int = 0            # instruction-formatting variant
    oft_head_depth: int = 2        # chunk-head MLP depth
    ab_mut: str = ""               # mutation tag, copied into every diag record
    ab_diag_append: bool = False   # append to --ab_diag instead of truncating (shard resume)
    ab_skip_jsonl: str = ""        # records already done; skip those (task, episode) pairs

    # ---- arm B (reanchor) controller parameters, fixed in VALIDATION_REANCHOR.md ----
    ra_window: int = 30        # look-back window in policy steps
    ra_ee_eps: float = 0.010   # metres of eef travel over the window below which "arm not moving"
    ra_obj_eps: float = 0.005  # metres of object-state travel over the window below which "no progress"
    ra_cmd_eps: float = 0.25   # mean |commanded xyz| over the window above which "policy is pushing"
    ra_min_t: int = 60         # never fire before this many env steps
    ra_max_esc: int = 2        # max escapes per episode
    ra_esc_steps: int = 10     # steps per escape maneuver
    ra_esc_dz: float = 0.6     # +z command during escape (fraction of OSC delta limit)
    ra_cooldown: int = 40      # steps after an escape before detection re-arms

    run_id_note: Optional[str] = None
    local_log_dir: str = "./experiments/logs"
    use_wandb: bool = False
    wandb_project: str = "YOUR_WANDB_PROJECT"
    wandb_entity: str = "YOUR_WANDB_ENTITY"
    seed: int = 7


class Reanchor:
    """Progress-gated re-anchoring controller.

    The released policy is memoryless (one action per observation, no history, no proprio in
    the prompt), so "re-planning" cannot be expressed as discarding a plan - there is none.
    The only state that accumulates is the physical one. This controller therefore detects the
    signature of a compounding failure - neither the end effector nor ANY object has moved for
    `window` consecutive steps - and breaks the closed loop by executing a short open-loop
    escape (open gripper, retreat upward), after which the policy re-plans from a state that
    is no longer the one it was stuck in.

    Escape action convention: env-side LIBERO/robosuite OSC_POSE delta. The gripper sign was
    measured in smoke_escape.py, not assumed: env gripper **+1 = close, -1 = open** (the harness's
    invert_gripper_action maps the policy's +1=open onto the env's -1). The escape therefore uses
    -1 to open the fingers before retreating, so a held object is released rather than dragged.
    """

    ESC_GRIP_OPEN = -1.0

    def __init__(self, cfg):
        self.cfg = cfg
        self.ee = deque(maxlen=cfg.ra_window + 1)
        self.obj = deque(maxlen=cfg.ra_window + 1)
        self.cmd = deque(maxlen=cfg.ra_window + 1)
        self.pending = 0
        self.escapes = 0
        self.cooldown = 0
        self.esc_steps_done = 0
        self.path_len = 0.0
        self.last_ee = None
        self.trigger_ts = []
        self.cmd_sum = 0.0
        self.cmd_n = 0

    def escape_action(self):
        dz = self.cfg.ra_esc_dz
        return [0.0, 0.0, dz, 0.0, 0.0, 0.0, self.ESC_GRIP_OPEN]

    @staticmethod
    def object_positions(obs):
        """World-frame object positions only.

        `obs["object-state"]` also contains <obj>_to_robot0_eef_pos entries, so it moves whenever
        the arm moves and is NOT a clean "did anything in the world move" signal. These keys are.
        """
        ks = [k for k in obs
              if k.endswith("_pos") and "_to_robot0_eef_pos" not in k and not k.startswith("robot0")]
        if not ks:
            return np.zeros(1)
        return np.concatenate([np.asarray(obs[k], dtype=np.float64).ravel() for k in sorted(ks)])

    def after_step(self, obs, t, cmd=None):
        ee = np.asarray(obs["robot0_eef_pos"], dtype=np.float64)
        obj = self.object_positions(obs)
        if self.last_ee is not None:
            self.path_len += float(np.linalg.norm(ee - self.last_ee))
        self.last_ee = ee
        self.ee.append(ee)
        self.obj.append(obj)
        if cmd is not None:
            c = float(np.linalg.norm(np.asarray(cmd, dtype=np.float64)[:3]))
            self.cmd.append(c)
            self.cmd_sum += c
            self.cmd_n += 1
        else:
            self.cmd.append(0.0)
        if self.cooldown > 0:
            self.cooldown -= 1
        if self.pending > 0:
            return
        if t < self.cfg.ra_min_t or self.escapes >= self.cfg.ra_max_esc or self.cooldown > 0:
            return
        if len(self.ee) < self.cfg.ra_window + 1 or len(self.cmd) < self.cfg.ra_window + 1:
            return
        d_ee = float(np.linalg.norm(self.ee[-1] - self.ee[0]))
        n = min(len(self.obj[0]), len(self.obj[-1]))
        d_obj = float(np.linalg.norm(self.obj[-1][:n] - self.obj[0][:n]))
        mean_cmd = float(np.mean(self.cmd))
        # stuck = physically not moving AND no object has moved AND the policy is still pushing
        if d_ee < self.cfg.ra_ee_eps and d_obj < self.cfg.ra_obj_eps and mean_cmd > self.cfg.ra_cmd_eps:
            self.pending = self.cfg.ra_esc_steps
            self.escapes += 1
            self.cooldown = self.cfg.ra_cooldown
            self.trigger_ts.append(int(t))
            # clear the windows so the same stationary stretch cannot re-trigger immediately
            self.ee.clear()
            self.obj.clear()
            self.cmd.clear()


@draccus.wrap()
def eval_libero(cfg: GenerateConfig) -> None:
    assert cfg.pretrained_checkpoint is not None, "cfg.pretrained_checkpoint must not be None!"
    if "image_aug" in cfg.pretrained_checkpoint:
        assert cfg.center_crop, "Expecting `center_crop==True` because model was trained with image augmentations!"
    assert not (cfg.load_in_8bit and cfg.load_in_4bit), "Cannot use both 8-bit and 4-bit quantization!"
    assert cfg.ab_arm in ARMS, f"bad ab_arm {cfg.ab_arm}"

    set_seed_everywhere(cfg.seed)
    cfg.unnorm_key = cfg.task_suite_name

    if cfg.ab_arm == "oft":
        # OFT arm: continuous L1 chunk policy. It is not an HF `norm_stats` model; the LoRA+head
        # checkpoint is applied on top of cfg.oft_base and carries the same libero_10 normalization.
        model = None
        _t0 = time.time()
        oft_policy = OL.OFTPolicy(cfg.oft_base, lora_r=cfg.oft_lora_r, lora_alpha=cfg.oft_lora_alpha,
                                  chunk=cfg.oft_k, head_width=cfg.oft_head_width, device="cuda",
                                  enable_grad_checkpoint=False, head_depth=cfg.oft_head_depth)
        OL.load_ckpt_into(oft_policy, cfg.oft_ckpt)
        oft_policy.set_unnorm_key(cfg.task_suite_name)
        oft_policy.eval()
        cfg.unnorm_key = cfg.task_suite_name
        processor = OL.load_processor(cfg.oft_base)
        values = None
        print(f"OFT policy loaded from {cfg.oft_ckpt} in {time.time() - _t0:.1f}s", flush=True)
    else:
        model = get_model(cfg)
        if cfg.model_family == "openvla":
            if cfg.unnorm_key not in model.norm_stats and f"{cfg.unnorm_key}_no_noops" in model.norm_stats:
                cfg.unnorm_key = f"{cfg.unnorm_key}_no_noops"
            assert cfg.unnorm_key in model.norm_stats, f"Action un-norm key {cfg.unnorm_key} not found in VLA `norm_stats`!"

        processor = get_processor(cfg) if cfg.model_family == "openvla" else None
        values = VT.action_value_vector(model) if cfg.ab_arm == "pmd" else None

    run_id = f"EVAL-{cfg.task_suite_name}-{cfg.model_family}-{DATE_TIME}"
    if cfg.run_id_note is not None:
        run_id += f"--{cfg.run_id_note}"
    os.makedirs(cfg.local_log_dir, exist_ok=True)
    local_log_filepath = os.path.join(cfg.local_log_dir, run_id + ".txt")
    log_file = open(local_log_filepath, "w")
    print(f"Logging to local log file: {local_log_filepath}")

    if cfg.use_wandb:
        wandb.init(entity=cfg.wandb_entity, project=cfg.wandb_project, name=run_id)

    benchmark_dict = benchmark.get_benchmark_dict()
    task_suite = benchmark_dict[cfg.task_suite_name]()
    num_tasks_in_suite = task_suite.n_tasks
    _task_end = min(cfg.task_end, num_tasks_in_suite)
    print(f"SHARD tasks [{cfg.task_start}, {_task_end})")
    log_file.write(f"SHARD tasks [{cfg.task_start}, {_task_end})\n")
    print(f"Task suite: {cfg.task_suite_name}")
    log_file.write(f"Task suite: {cfg.task_suite_name}\n")
    print(f"ARM {cfg.ab_arm} k={cfg.ab_k} temp={cfg.ab_temp} beta={cfg.ab_beta}")
    log_file.write(f"ARM {cfg.ab_arm} k={cfg.ab_k} temp={cfg.ab_temp} beta={cfg.ab_beta}\n")
    print(f"EPISODES per task [{cfg.ab_ep_start}, {cfg.num_trials_per_task})")
    log_file.write(f"EPISODES per task [{cfg.ab_ep_start}, {cfg.num_trials_per_task})\n")

    resize_size = get_image_resize_size(cfg)

    diag_f = open(cfg.ab_diag, "a" if cfg.ab_diag_append else "w") if cfg.ab_diag else None
    _skip = set()
    if cfg.ab_skip_jsonl and os.path.exists(cfg.ab_skip_jsonl):
        for _line in open(cfg.ab_skip_jsonl):
            _line = _line.strip()
            if _line:
                _r = json.loads(_line)
                _skip.add((int(_r["task_id"]), int(_r["episode_idx"])))
        print(f"resume: {len(_skip)} episodes already recorded, skipping them", flush=True)

    total_episodes, total_successes = 0, 0
    for task_id in tqdm.tqdm(range(cfg.task_start, _task_end)):
        task = task_suite.get_task(task_id)
        initial_states = task_suite.get_task_init_states(task_id)
        env, task_description = get_libero_env(task, cfg.model_family, resolution=256)

        task_episodes, task_successes = 0, 0
        for episode_idx in tqdm.tqdm(range(cfg.ab_ep_start, cfg.num_trials_per_task)):
            print(f"\nTask: {task_description}")
            log_file.write(f"\nTask: {task_description}\n")

            if (task_id, episode_idx) in _skip:
                task_episodes += 1
                total_episodes += 1
                continue
            if cfg.ab_episode_seed:
                set_seed_everywhere(cfg.seed * 100000 + task_id * 1000 + episode_idx)

            env.reset()
            obs = env.set_init_state(initial_states[episode_idx])

            t = 0
            replay_images = []
            if cfg.task_suite_name == "libero_spatial":
                max_steps = 220
            elif cfg.task_suite_name == "libero_object":
                max_steps = 280
            elif cfg.task_suite_name == "libero_goal":
                max_steps = 300
            elif cfg.task_suite_name == "libero_10":
                max_steps = 520
            elif cfg.task_suite_name == "libero_90":
                max_steps = 400

            ra = Reanchor(cfg) if (cfg.ab_arm == "reanchor" or
                                   (cfg.ab_arm == "oft" and cfg.oft_ra)) else None
            oft_queue = []
            ep = {"task_id": task_id, "episode_idx": episode_idx, "arm": cfg.ab_arm,
                  "task": task_description,
                  "k": cfg.ab_k, "temp": cfg.ab_temp, "mut": cfg.ab_mut,
                  "exec_k": cfg.oft_exec_k, "crop": cfg.oft_crop, "clip": cfg.oft_clip,
                  "ra": bool(cfg.oft_ra), "prompt": cfg.oft_prompt,
                  "ents": [], "margins": [], "changed": [], "grip_flip": []}
            t_start = time.time()
            done = False

            print(f"Starting episode {task_episodes+1}...")
            log_file.write(f"Starting episode {task_episodes+1}...\n")
            while t < max_steps + cfg.num_steps_wait:
                try:
                    if t < cfg.num_steps_wait:
                        obs, reward, done, info = env.step(get_libero_dummy_action(cfg.model_family))
                        t += 1
                        continue

                    # --- arm B: open-loop escape maneuver (no policy query) ---
                    if ra is not None and ra.pending > 0:
                        oft_queue.clear()   # a stale chunk must not survive an escape maneuver
                        obs, reward, done, info = env.step(ra.escape_action())
                        ra.pending -= 1
                        ra.esc_steps_done += 1
                        ra.after_step(obs, t)
                        if done:
                            task_successes += 1
                            total_successes += 1
                            break
                        t += 1
                        continue

                    img = get_libero_image(obs, resize_size)
                    if cfg.ab_save_videos:
                        replay_images.append(img)
                    if (cfg.ab_arm != "oft") or (len(oft_queue) == 0):
                        if cfg.ab_arm == "oft":
                            inputs = OL.build_inputs_rsi(
                                processor, img, task_description,
                                crop=cfg.oft_crop if cfg.center_crop else 0.0,
                                prompt_variant=cfg.oft_prompt)
                        else:
                            inputs = VT.build_inputs(processor, img, task_description,
                                                     center_crop=cfg.center_crop)

                    if cfg.ab_arm == "oft":
                        # one forward pass -> K continuous actions, executed open-loop
                        if not oft_queue:
                            pred, _h = oft_policy.predict_chunk(inputs["input_ids"], inputs["pixel_values"])
                            pred = np.asarray(pred, dtype=np.float64)
                            if cfg.oft_clip > 0.0:
                                pred[:, :6] = np.clip(pred[:, :6], -cfg.oft_clip, cfg.oft_clip)
                            _n_exec = int(cfg.oft_exec_k) if cfg.oft_exec_k > 0 else int(pred.shape[0])
                            _acts = oft_policy.unnormalize_action(pred)[:_n_exec]
                            for _a in _acts:
                                # NOTE: no gripper post-processing here. The harness applies
                                # normalize_gripper_action + invert_gripper_action exactly once,
                                # to every arm, after the arm branch (below). Doing it here as well
                                # double-maps the gripper (p=1 -> env open -> re-binarised to close),
                                # which pins the gripper shut for the whole episode.
                                oft_queue.append(np.asarray(_a, dtype=np.float64).copy())
                            ep["n_queries"] = ep.get("n_queries", 0) + 1
                        action = oft_queue.pop(0)
                        ep["n_chunk_used"] = ep.get("n_chunk_used", 0) + 1
                    elif cfg.ab_arm == "vote":
                        d = VT.decode(model, inputs, cfg.unnorm_key, k=cfg.ab_k,
                                      temperature=cfg.ab_temp, do_sample=True, mask=True)
                        mode_tok = VT.agg_vote_mode(d["tok"], tiebreak_row=0)
                        action = VT.action_from_tokens(model, mode_tok[None, :], cfg.unnorm_key)[0]
                        probs = np.stack([np.asarray(p).mean(0) for p in d["dists"]], axis=0)
                        ent = -np.sum(np.clip(probs, 1e-12, None) * np.log(np.clip(probs, 1e-12, None)), axis=1)
                        marg = np.array([np.unique(d["tok"][:, dd], return_counts=True)[1].max() / cfg.ab_k
                                         for dd in range(d["tok"].shape[1])])
                        ep["ents"].append(float(ent.mean()))
                        ep["margins"].append(float(marg.mean()))
                        ep["changed"].append(float(np.mean(d["tok"][:, :6] != d["tok"][0, :6])))
                        ep["grip_flip"].append(float(np.mean(d["tok"][:, 6] != d["tok"][0, 6])))
                    elif cfg.ab_arm == "gvote":
                        # Margin-gated vote: deliberate only where the 4 samples agree.
                        d = VT.decode(model, inputs, cfg.unnorm_key, k=cfg.ab_k,
                                      temperature=cfg.ab_temp, do_sample=True, mask=True)
                        mf = np.array([np.unique(d["tok"][:, dd], return_counts=True)[1].max() / cfg.ab_k
                                       for dd in range(d["tok"].shape[1])])
                        margin = float(mf.mean())
                        probs = np.stack([np.asarray(p).mean(0) for p in d["dists"]], axis=0)
                        ent = -np.sum(np.clip(probs, 1e-12, None) * np.log(np.clip(probs, 1e-12, None)), axis=1)
                        ep["ents"].append(float(ent.mean()))
                        ep["margins"].append(margin)
                        if margin >= cfg.gv_margin:
                            mode_tok = VT.agg_vote_mode(d["tok"], tiebreak_row=0)
                            action = VT.action_from_tokens(model, mode_tok[None, :], cfg.unnorm_key)[0]
                            ep["gated_in"] = ep.get("gated_in", 0) + 1
                        else:
                            dg = VT.decode(model, inputs, cfg.unnorm_key, k=1, do_sample=False, mask=False)
                            action = dg["acts"][0]
                            ep["gated_out"] = ep.get("gated_out", 0) + 1
                    elif cfg.ab_arm == "pmd":
                        d = VT.decode(model, inputs, cfg.unnorm_key, k=1, do_sample=False, mask=False)
                        action = VT.agg_posterior_mean(d["dists"], values)
                    else:  # base / reanchor use the identical greedy decode step
                        d = VT.decode(model, inputs, cfg.unnorm_key, k=1, do_sample=False, mask=False)
                        action = d["acts"][0]

                    action = np.asarray(action, dtype=np.float64).copy()
                    action = normalize_gripper_action(action, binarize=True)
                    if cfg.model_family == "openvla":
                        action = invert_gripper_action(action)

                    obs, reward, done, info = env.step(action.tolist())
                    if ra is not None:
                        ra.after_step(obs, t, cmd=action)
                    if done:
                        task_successes += 1
                        total_successes += 1
                        break
                    t += 1

                except Exception as e:
                    print(f"Caught exception: {e}")
                    log_file.write(f"Caught exception: {e}\n")
                    break

            task_episodes += 1
            total_episodes += 1

            if cfg.ab_save_videos:
                save_rollout_video(
                    replay_images, total_episodes, success=done, task_description=task_description, log_file=log_file
                )

            print(f"Success: {done}")
            print(f"# episodes completed so far: {total_episodes}")
            print(f"# successes: {total_successes} ({total_successes / total_episodes * 100:.1f}%)")
            log_file.write(f"Success: {done}\n")
            log_file.write(f"# episodes completed so far: {total_episodes}\n")
            log_file.write(f"# successes: {total_successes} ({total_successes / total_episodes * 100:.1f}%)\n")
            log_file.flush()

            if diag_f is not None:
                n_ps = int(len(ep["ents"]))
                ep["success"] = bool(done)
                ep["n_policy_steps"] = n_ps
                ep["n_env_steps"] = int(t)
                ep["wall_s"] = float(time.time() - t_start)
                ep["mean_entropy"] = float(np.mean(ep.pop("ents"))) if n_ps else None
                ep["mean_margin"] = float(np.mean(ep.pop("margins"))) if ep["margins"] else None
                ep["mean_changed"] = float(np.mean(ep.pop("changed"))) if ep["changed"] else None
                ep["mean_grip_flip"] = float(np.mean(ep.pop("grip_flip"))) if ep["grip_flip"] else None
                ep.pop("margins", None); ep.pop("changed", None); ep.pop("grip_flip", None)
                if cfg.ab_arm == "gvote":
                    gi = ep.get("gated_in", 0); go = ep.get("gated_out", 0)
                    ep["gate_in_frac"] = float(gi / (gi + go)) if (gi + go) else None
                if ra is not None:
                    ep["n_escapes"] = int(ra.escapes)
                    ep["n_escape_steps"] = int(ra.esc_steps_done)
                    ep["escape_ts"] = ra.trigger_ts
                    ep["eef_path_m"] = float(ra.path_len)
                    ep["mean_cmd_xyz"] = float(ra.cmd_sum / ra.cmd_n) if ra.cmd_n else None
                diag_f.write(json.dumps(ep) + "\n")
                diag_f.flush()

        print(f"Current task success rate: {float(task_successes) / float(task_episodes)}")
        print(f"Current total success rate: {float(total_successes) / float(total_episodes)}")
        log_file.write(f"Current task success rate: {float(task_successes) / float(task_episodes)}\n")
        log_file.write(f"Current total success rate: {float(total_successes) / float(total_episodes)}\n")
        log_file.flush()
        if cfg.use_wandb:
            wandb.log({
                f"success_rate/{task_description}": float(task_successes) / float(task_episodes),
                f"num_episodes/{task_description}": task_episodes,
            })

    log_file.close()
    if diag_f is not None:
        diag_f.close()
    if cfg.use_wandb:
        wandb.log({"success_rate/total": float(total_successes) / float(total_episodes),
                   "num_episodes/total": total_episodes})
        wandb.save(local_log_filepath)


if __name__ == "__main__":
    eval_libero()
