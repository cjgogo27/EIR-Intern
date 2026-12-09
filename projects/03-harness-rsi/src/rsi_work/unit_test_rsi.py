"""unit_test_rsi.py - test everything that does not need an EGL environment."""
import json
import sys

import numpy as np
import torch

sys.path.insert(0, "/data2/cjtest_method/rsi_loop/code")
import rsi_lib as RL

print("torch", torch.__version__, "cuda", torch.cuda.is_available())
img = (np.random.default_rng(0).random((224, 224, 3)) * 255).astype(np.uint8)
ck = "/data2/cjtest_beat/rsi/ckpt/champ_step25000.pt"
runner = RL.Runner(ck, chunk=8)
env_acts, pred, _ = runner.act_chunk_from_image(img, "put both the moka pots on the stove")
print("act shapes", env_acts.shape, pred.shape)
print("pred range", float(pred.min()), float(pred.max()), "grip", pred[:, 6].min(), pred[:, 6].max())
print("env range", float(env_acts.min()), float(env_acts.max()))
for m in range(4):
    s = RL.trigger_seed(1, 1000, 4, m)
    e = RL.smooth_noise(s)
    cand = pred + e
    print("cand", m, "std", float(e.std()), "valid", RL.validity(cand), "grip_range",
          float(cand[:, 6].min()), float(cand[:, 6].max()))
a = RL.proc_action(env_acts[0])
print("proc_action", a, a.shape)
np.savez_compressed("/tmp/test_corr.npz", imgs=np.stack([img, img]).astype(np.uint8),
                    acts=np.stack([pred, pred]).astype(np.float32),
                    meta=json.dumps([{"task": 0, "ep": 1}, {"task": 1, "ep": 2}]))
z = np.load("/tmp/test_corr.npz", allow_pickle=True)
print("npz", z["imgs"].shape, z["acts"].shape, json.loads(str(z["meta"])))
print("OK")