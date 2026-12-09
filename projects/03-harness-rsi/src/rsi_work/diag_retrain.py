"""diag_retrain.py - does the retrained head reproduce its training targets, and what does it do on eval?"""
import json
import sys

import numpy as np
import torch

sys.path.insert(0, "/data2/cjtest_method/rsi_loop/code")
import rsi_lib as RL

z = np.load("/data2/cjtest_method/rsi_loop/runs/practice_r1/corrections_w0.npz", allow_pickle=True)
imgs = z["imgs"]; acts = z["acts"]; meta = json.loads(str(z["meta"]))
print("corrections", imgs.shape, acts.shape)

for tag, ck in [("pi0", "/data2/cjtest_method/rsi_loop/ckpt/pi0/step_3000.pt"),
                ("cand400", "/data2/cjtest_method/rsi_loop/ckpt/round_1b/step_400.pt")]:
    r = RL.Runner(ck)
    errs = []
    for i in range(min(5, len(imgs))):
        t = meta[i]["task"]
        lang = ["put both the alphabet soup and the tomato sauce in the basket"][0]
        from libero.libero import benchmark
        suite = benchmark.get_benchmark_dict()["libero_10"]()
        lang = suite.get_task(t).language
        _, pred = r.act_chunk_from_image(imgs[i], lang)
        err = float(np.abs(pred - acts[i]).mean())
        errs.append(err)
        print(tag, i, "mae", round(err, 4), "pred_range", round(float(pred.min()), 2), round(float(pred.max()), 2),
              "target_range", round(float(acts[i].min()), 2), round(float(acts[i].max()), 2))
    print(tag, "mean mae", round(float(np.mean(errs)), 4))