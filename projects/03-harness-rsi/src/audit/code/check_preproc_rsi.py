"""check_preproc.py - asserts the training/validation preprocessing equals the eval harness.

Four assertions, all on real demonstration frames:
  A. oft_data.to_eval_224(raw) == get_libero_image({"agentview_image": raw}, 224)
     (the harness's own function: 180-degree flip + JPEG round-trip + lanczos3 resize)
  B. the 180-degree flip is actually applied (flipped vs unflipped differ materially)
  C. oft_lib.build_inputs_eval(...) == long/code/vla_tools.build_inputs(...) bitwise
     (my re-implementation vs the parent harness's function that every archived arm used)
  D. the fast training pixel path == the checkpoint's PrismaticImageProcessor
"""
import json
import sys

import numpy as np
import torch
from PIL import Image

sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
sys.path.insert(0, "/data2/cjtest_beat/repos/openvla")
sys.path.insert(0, "/data2/cjtest_beat/repos/LIBERO")
sys.path.insert(0, "/data2/cjtest_beat/long/code")

import oft_data_rsi as OD
import oft_lib_rsi as OL
from experiments.robot.libero.libero_utils import get_libero_image

OUT = {}


def main():
    proc = OL.load_processor("/data2/cjtest_beat/ckpt/openvla-7b-finetuned-libero-10")
    data = OD.DemoData("/data2/cjtest_beat/oft/data/prepped", chunk=8)
    res = {"A_equal": [], "B_flip_diff": [], "C_bitexact": [], "D_max_abs_diff": []}
    for tid, frame_i in [(0, 100), (4, 500), (8, 1000), (3, 200)]:
        raw = data.image(tid, frame_i)
        a = OD.to_eval_224(raw)
        b = get_libero_image({"agentview_image": raw}, 224)
        res["A_equal"].append(bool(np.array_equal(a, b)))
        unflipped = np.asarray(__import__("PIL.Image", fromlist=["Image"]).Image.fromarray(raw).resize((224, 224))) \
            if False else None
        # B: compare flipped vs unflipped render of the same frame
        raw_unflipped = raw
        from experiments.robot.libero.libero_utils import resize_image
        b_un = resize_image(raw_unflipped.copy(), (224, 224))
        res["B_flip_diff"].append(float(np.abs(a.astype(int) - b_un.astype(int)).mean()))

        # C: my build_inputs_eval vs the parent harness's vla_tools.build_inputs
        import vla_tools as VT
        x1 = OL.build_inputs_eval(proc, a, data.language[tid], center_crop=True)
        x2 = VT.build_inputs(proc, a, data.language[tid], center_crop=True)
        same_ids = bool(torch.equal(x1["input_ids"], x2["input_ids"]))
        dpx = float((x1["pixel_values"].float() - x2["pixel_values"].float()).abs().max())
        res["C_bitexact"].append({"task": tid, "input_ids_equal": same_ids, "pixel_max_abs_diff": dpx})

        # D: fast training pixel path vs the checkpoint's own image processor
        sub = OD.TrainAug(seed=0)
        aug = sub(a)
        t = torch.from_numpy(np.ascontiguousarray(aug)).permute(2, 0, 1).float().div_(255.0).unsqueeze(0)
        np_ = proc.image_processor.tvf_normalize_params
        m1 = torch.tensor(np_[0]["mean"]).view(1, 3, 1, 1); s1 = torch.tensor(np_[0]["std"]).view(1, 3, 1, 1)
        m2 = torch.tensor(np_[1]["mean"]).view(1, 3, 1, 1); s2 = torch.tensor(np_[1]["std"]).view(1, 3, 1, 1)
        fast = torch.cat([(t - m1) / s1, (t - m2) / s2], dim=1)
        ref = proc.image_processor([Image.fromarray(aug)], return_tensors="pt")["pixel_values"]
        res["D_max_abs_diff"].append(float((fast - ref).abs().max()))
        print(f"task {tid} frame {frame_i}: A={res['A_equal'][-1]} flipdiff={res['B_flip_diff'][-1]:.1f} "
              f"C={dpx:.2e} D={res['D_max_abs_diff'][-1]:.2e}", flush=True)

    # E: the RSI parametric input builder at its defaults equals the delivered harness bitwise,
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
    assert all(x["crop_px_maxdiff"] > 0.0 and x["prompt_ids_differ"] for x in res["E_mutation_differs"]), \
        "a mutation knob is inert (crop or prompt did not change the model input)"

    assert all(res["A_equal"]), "to_eval_224 != harness get_libero_image"
    assert all(x > 5.0 for x in res["B_flip_diff"]), "flip appears not to be applied"
    assert all(x["input_ids_equal"] and x["pixel_max_abs_diff"] == 0.0 for x in res["C_bitexact"]), \
        "build_inputs_eval differs from vla_tools.build_inputs"
    assert all(x < 1e-4 for x in res["D_max_abs_diff"]), "fast pixel path differs from the processor"
    res["ALL_PASS"] = True
    json.dump(res, open("/data2/cjtest_beat/rsi/res/check_preproc.json", "w"), indent=1)
    print("PREPROC_OK", json.dumps({k: (v if k != 'C_bitexact' else v) for k, v in res.items()})[:600])


if __name__ == "__main__":
    main()