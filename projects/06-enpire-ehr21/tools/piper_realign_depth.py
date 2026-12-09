"""Re-register saved native depth to measured raw RGB without robot access."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np

from enpire.env.forge.piper.projection import align_native_depth


def overlay_edges(image, native_depth_m, output):
    """Show only projected source discontinuities visible in the z-buffer."""
    z = native_depth_m
    valid = z > 0
    edge = np.zeros(z.shape, bool)
    edge[:, 1:] |= valid[:, 1:] & valid[:, :-1] & (abs(np.diff(z, axis=1)) > .015)
    edge[1:, :] |= valid[1:, :] & valid[:-1, :] & (abs(np.diff(z, axis=0)) > .015)
    source = output['source_depth_index']
    visible = source >= 0
    mask = np.zeros(source.shape, bool)
    mask[visible] = edge.ravel()[source[visible]]
    overlay = image.copy()
    overlay[mask] = (0, 255, 0)
    return overlay, mask


def realign(capture, session_path, output):
    capture, output = capture.resolve(), output.resolve()
    manifest = capture / 'native-capture.json'
    meta = json.loads(manifest.read_text())
    session = json.loads(session_path.read_text())
    if meta['alignment'] != 'disabled_native_sensor_grids':
        raise ValueError('Input must be unaligned original depth, not SDK D2C output')
    output.mkdir(parents=True, exist_ok=False)
    report = {
        'source_capture': str(manifest), 'source_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest(),
        'intrinsics_session': str(session_path.resolve()),
        'intrinsics_session_sha256': hashlib.sha256(session_path.read_bytes()).hexdigest(),
        'hardware_accessed': False, 'experiment_configuration_modified': False,
        'physical_alignment_verified': False, 'roles': {},
        'comparison': 'Both columns use the SAME native frame and factory depth-to-color transform. Only target RGB K/D changes; the factory column is not a replay of SDK rasterization.',
    }
    for role, camera in meta['roles'].items():
        if camera['camera_parameters']['isMirrored']:
            raise ValueError('Mirrored native data is unsupported')
        depth_model = camera['profiles']['depth']
        reference = session['intrinsics'][role]['data']
        if reference['role'] != role:
            raise ValueError('RGB calibration role mismatch')
        rgb = camera['profiles']['color']
        i, d = rgb['intrinsic'], rgb['distortion']
        factory_ref = dict(role=role, image_size=[i['width'], i['height']],
                           K=[[i['fx'], 0, i['cx']], [0, i['fy'], i['cy']], [0, 0, 1]],
                           D=[d[key] for key in ('k1', 'k2', 'p1', 'p2', 'k3')])
        if any(d[key] != 0 for key in ('k4', 'k5', 'k6')):
            raise ValueError('Factory comparison requires the recorded five-coefficient model')
        records = []
        for index, frame in enumerate(camera['frames']):
            source = Path(frame['folder'])
            raw = cv2.imread(str(source/'depth_native_u16.png'), cv2.IMREAD_UNCHANGED)
            image = cv2.imread(str(source/'color.png'))
            if image is None or list(image.shape[1::-1]) != reference['image_size']:
                raise ValueError('Native RGB image does not match measured calibration size')
            args = (raw, frame['scale_mm'], depth_model['intrinsic'], depth_model['distortion'], camera['depth_to_color'])
            aligned = align_native_depth(*args, reference)
            factory = align_native_depth(*args, factory_ref)
            target = output / role / f'frame_{index:02d}'
            target.mkdir(parents=True)
            np.save(target/'depth_aligned_m.npy', aligned['depth_m'], allow_pickle=False)
            np.save(target/'source_depth_index.npy', aligned['source_depth_index'], allow_pickle=False)
            cv2.imwrite(str(target/'color.png'), image)
            measured_overlay, measured_mask = overlay_edges(image, raw*frame['scale_mm']/1000, aligned)
            factory_overlay, factory_mask = overlay_edges(image, raw*frame['scale_mm']/1000, factory)
            cv2.imwrite(str(target/'aligned_edges.png'), measured_overlay)
            cv2.imwrite(str(target/'factory_edges.png'), factory_overlay)
            cv2.imwrite(str(target/'aligned_edge_mask.png'), measured_mask.astype(np.uint8)*255)
            cv2.imwrite(str(target/'factory_edge_mask.png'), factory_mask.astype(np.uint8)*255)
            row = {'source': str(source), 'output': str(target), 'projection': aligned['metadata'],
                   'K': aligned['K'].tolist(), 'D': aligned['D'].tolist(),
                   'input_sha256': {name: hashlib.sha256((source/name).read_bytes()).hexdigest()
                                    for name in ('color.png', 'depth_native_u16.png')}}
            (target/'projection.json').write_text(json.dumps(row, indent=2)+'\n')
            records.append(row)
        report['roles'][role] = records
    (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path, help='Directory with native-capture.json')
    parser.add_argument('--session', type=Path, required=True, help='Calibration session containing per-camera measured intrinsics')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = realign(args.capture, args.session, args.output)
    print(json.dumps({'output': str(args.output.resolve()), 'frames': {r:len(f) for r,f in result['roles'].items()}}, indent=2))


if __name__ == '__main__':
    main()
