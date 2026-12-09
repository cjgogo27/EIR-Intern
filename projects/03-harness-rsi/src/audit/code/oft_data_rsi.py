"""oft_data.py - LIBERO-Long demonstrations for the OFT continuous-chunk policy.

Preprocessing contract (checked by check_preproc.py against the eval harness):
  * demo frames are stored raw (128x128 RGB, unflipped);
  * the *first* transform is the harness's own `img[::-1, ::-1]` 180-degree flip followed by
    `resize_image(img, (224, 224))` - i.e. exactly what get_libero_image() does at eval time;
  * train samples then get random-resized-crop (scale 0.8-1.0, ratio 0.9-1.1) + colour jitter
    (the OFT `image_aug=True` recipe);
  * validation samples get the eval transform itself (center crop 0.9 through
    oft_lib.build_inputs_eval), so the validation input path is byte-identical to eval.
"""
import json
import os

import numpy as np
import torch
import torchvision.transforms as T
import torchvision.transforms.functional as TF
from PIL import Image

# the harness's own function: JPEG round-trip + lanczos3 resize to 224
import sys
sys.path.insert(0, "/data2/cjtest_beat/repos/LIBERO")
sys.path.insert(0, "/data2/cjtest_beat/repos/openvla")
from experiments.robot.libero.libero_utils import resize_image


def to_eval_224(img128):
    """raw demo frame (128,128,3) uint8 -> the exact image get_libero_image() would produce."""
    return np.asarray(resize_image(np.asarray(img128)[::-1, ::-1], (224, 224)))


class DemoData:
    """All 10 LIBERO-Long tasks preloaded in RAM; task-homogeneous batches."""

    def __init__(self, prep_dir, chunk=8, holdout=tuple(range(45, 50))):
        meta = json.load(open(os.path.join(prep_dir, "tasks.json")))
        self.chunk = int(chunk)
        self.n_tasks = int(meta["n_tasks"])
        self.language = {}
        self.name = {}
        self.imgs, self.acts, self.demo_frames = [], [], []
        for tid in range(self.n_tasks):
            z = np.load(os.path.join(prep_dir, f"task_{tid}.npz"))
            self.imgs.append(z["imgs"])
            self.acts.append(z["acts"].astype(np.float32))
            offs, lens = z["offs"], z["lens"]
            fr = []
            for d, (o, L) in enumerate(zip(offs, lens)):
                fr.append((int(o), int(L), d))
            self.demo_frames.append(fr)
            self.language[tid] = meta["tasks"][str(tid)]["language"]
            self.name[tid] = meta["tasks"][str(tid)]["name"]
        self.holdout = set(holdout)
        # per-task frame indices for train / held-out demonstration frames
        self.train_idx, self.held_idx = {}, {}
        for tid in range(self.n_tasks):
            tr, he = [], []
            for (o, L, d) in self.demo_frames[tid]:
                tgt = he if d in self.holdout else tr
                tgt.extend(range(o, o + L))
            self.train_idx[tid] = np.asarray(tr, dtype=np.int64)
            self.held_idx[tid] = np.asarray(he, dtype=np.int64)
        self.n_frames_total = int(sum(len(v) for v in self.train_idx.values()) +
                                  sum(len(v) for v in self.held_idx.values()))

    # ---- target extraction ------------------------------------------------------------------
    def chunk_target(self, tid, frame):
        """-> (K,7) env-unit actions, (K,) validity mask, starting at absolute frame index."""
        acts = self.acts[tid]
        # find the demo this frame belongs to (linear scan; 50 demos)
        for (o, L, d) in self.demo_frames[tid]:
            if o <= frame < o + L:
                t = frame - o
                k = min(self.chunk, L - t)
                ch = np.zeros((self.chunk, 7), dtype=np.float32)
                ch[:k] = acts[frame:frame + k]
                if k < self.chunk:  # pad by repeating the final action, masked out of the loss
                    ch[k:] = acts[frame + k - 1]
                mask = (np.arange(self.chunk) < k).astype(np.float32)
                return ch, mask, int(d), int(t)
        raise IndexError(frame)

    def image(self, tid, frame):
        return self.imgs[tid][frame]


class TrainAug:
    """Random resized crop + colour jitter on the eval-224 image (OFT image_aug recipe)."""

    def __init__(self, size=224, scale=(0.8, 1.0), ratio=(0.9, 1.1),
                 jitter=(0.2, 0.2, 0.2, 0.05), seed=0):
        self.size = size
        self.scale = scale
        self.ratio = ratio
        self.cj = T.ColorJitter(brightness=jitter[0], contrast=jitter[1],
                                saturation=jitter[2], hue=jitter[3])
        self.rng = np.random.default_rng(seed)

    def __call__(self, img224):
        t = torch.from_numpy(np.ascontiguousarray(img224)).permute(2, 0, 1)  # uint8 CHW
        i, j, h, w = T.RandomResizedCrop.get_params(t, scale=self.scale, ratio=self.ratio)
        t = TF.resized_crop(t, i, j, h, w, [self.size, self.size],
                            interpolation=T.InterpolationMode.BICUBIC, antialias=True)
        t = self.cj(t)
        return np.asarray(t.permute(1, 2, 0).clamp(0, 255), dtype=np.uint8)


class TrainDataset(torch.utils.data.Dataset):
    def __init__(self, data: DemoData, chunk=8, seed=0, aug=True):
        self.d = data
        self.chunk = chunk
        self.aug = TrainAug(seed=seed) if aug else None
        self.imgs = data.imgs
        self.acts = data.acts

    def __len__(self):
        return sum(len(v) for v in self.d.train_idx.values())

    def __getitem__(self, item):
        tid, frame = item
        img224 = to_eval_224(self.d.image(tid, frame))
        img = self.aug(img224) if self.aug is not None else img224
        ch, mask, _, _ = self.d.chunk_target(tid, frame)
        return img, ch, mask, tid


class TaskBatchSampler:
    """Infinite, task-homogeneous batches (all samples in a batch share one prompt)."""

    def __init__(self, data: DemoData, batch=32, seed=0, task_cycle=True):
        self.data = data
        self.batch = int(batch)
        self.seed = int(seed)
        self.task_cycle = task_cycle
        self.epoch = 0
        self.rng = np.random.default_rng(seed)

    def __iter__(self):
        while True:
            if self.task_cycle:
                tid = int(self.rng.integers(0, self.data.n_tasks))
            else:
                tid = int(self.rng.integers(0, self.data.n_tasks))
            idx = self.data.train_idx[tid]
            sel = self.rng.integers(0, len(idx), size=self.batch)
            yield [(tid, int(idx[s])) for s in sel]


def collate(batch):
    """batch -> (imgs uint8 [B,224,224,3], targets [B,K,7], masks [B,K,1], tid)"""
    imgs = np.stack([b[0] for b in batch], 0)
    tgt = np.stack([b[1] for b in batch], 0)
    msk = np.stack([b[2] for b in batch], 0)
    tid = batch[0][3]
    assert all(b[3] == tid for b in batch), "batch must be task-homogeneous"
    return imgs, tgt, msk, int(tid)