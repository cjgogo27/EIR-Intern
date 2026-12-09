#!/usr/bin/env python3
"""Audit or export a runtime-only source bundle; never delete source files."""
from __future__ import annotations
import argparse
from collections import defaultdict
import hashlib
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SKIP_NAMES = {'.git', '.github', '.githooks', '.venv', 'venv', '__pycache__',
              '.cache', '.pytest_cache', '.ruff_cache', '.mypy_cache', '.codex',
              '.claude', '.vscode', 'node_modules', '.env', 'auth.json'}
VIDEOS = {'.mp4', '.mov', '.avi', '.mkv', '.webm', '.m4v', '.wmv', '.mpeg', '.mpg', '.bag', '.db3', '.mcap'}
TREES = ['enpire', 'assets', 'third_party', '.local/models/sam3',
         '.local/models/Qwen3-VL-8B-Instruct-FP8', '.local/vendor/sam3',
         '.local/vendor/agx_arm_urdf', '.local/vendor/OrbbecSDK_v1.10.37',
         '.local/vendor/piper_sdk', 'ENPIRE_ehr_21',
         'tools/camera_calibration', 'tools/handeye_calibration',
         'tools/tcp_calibration', 'tools/rgbd_calibration', 'tools/depth_alignment']
FILES = ['pyproject.toml', 'uv.lock', 'README.md', 'AGENTS.md', 'VERSION',
         'LICENSE', 'THIRD_PARTY_LICENSES.md', 'THIRD_PARTY_NOTICES.md',
         '.local/stations/piper.yaml', 'outputs/piper-console/agent-config.json',
         'outputs/piper-migration/model-planning/manifest.json',
         'outputs/piper-migration/model-planning-open/manifest.json']


def excluded(p: Path) -> bool:
    rel = p.relative_to(ROOT)
    if any(x in SKIP_NAMES or x.endswith('.egg-info') for x in rel.parts):
        return True
    if p.name.startswith('.env.') or p.suffix.lower() in VIDEOS | {'.pyc', '.pyo', '.log', '.pid'}:
        return True
    # Keep EHR's build directories: they contain required native libraries.
    if rel.parts[0] == 'ENPIRE_ehr_21' and ('log' in rel.parts or 'logs' in rel.parts or p.name == 'pid.txt'):
        return True
    return False


def audit():
    import yaml
    selected: set[Path] = set()
    def add(p):
        if excluded(p):
            return
        if not p.exists() and not p.is_symlink():
            raise ValueError(f'Missing required path: {p.relative_to(ROOT)}')
        selected.add(p)
        if p.is_dir() and not p.is_symlink():
            for child in sorted(p.iterdir()):
                add(child)
    for name in TREES + FILES:
        add(ROOT / name)
    for p in (ROOT / 'tools').iterdir():
        if p.is_file() and p.suffix in {'.py', '.sh'} and not p.name.startswith(('test_', 'conftest')):
            add(p)
    station_path = ROOT / '.local/stations/piper.yaml'
    station = yaml.safe_load(station_path.read_text())
    asset_paths = []
    for name, asset in station['assets'].items():
        path = (station_path.parent / asset['path']).resolve()
        path.relative_to(ROOT)
        if hashlib.sha256(path.read_bytes()).hexdigest() != asset['sha256']:
            raise ValueError(f'Station asset checksum mismatch: {name}')
        add(path)
        asset_paths.append(str(path.relative_to(ROOT)))
    sdk = (station_path.parent / station['orbbec_sdk']).resolve()
    if sdk not in selected:
        raise ValueError('The configured camera SDK is not in the bundle')
    sys.path.insert(0, str(ROOT))
    from enpire.env.forge.cap.agent.llm_profile import validate_profile
    validate_profile(json.loads((ROOT / 'outputs/piper-console/agent-config.json').read_text()))
    for name in ['third_party/curobo/pyproject.toml', 'third_party/pyroki/pyproject.toml',
                 'third_party/i2rt/pyproject.toml', '.local/vendor/sam3/sam3/model_builder.py',
                 '.local/models/sam3/sam3.pt', 'ENPIRE_ehr_21/ws_ehr_share/install/setup.bash']:
        if ROOT / name not in selected:
            raise ValueError(f'Required source or model missing: {name}')
    model = ROOT / '.local/models/Qwen3-VL-8B-Instruct-FP8'
    index = json.loads((model / 'model.safetensors.index.json').read_text())
    for name in set(index['weight_map'].values()):
        if model / name not in selected or (model / name).stat().st_size < 1024:
            raise ValueError(f'Missing Qwen shard: {name}')
    links = 0
    sizes = defaultdict(int)
    for p in sorted(selected):
        if p.is_symlink():
            links += 1
            target = p.resolve(strict=True)
            if os.path.isabs(os.readlink(p)) or target not in selected:
                raise ValueError(f'Nonportable or excluded symlink target: {p.relative_to(ROOT)}')
        elif p.is_file():
            size = p.stat().st_size
            rel = p.relative_to(ROOT)
            group = '/'.join(rel.parts[:3]) if rel.parts[0] == '.local' else rel.parts[0]
            sizes[group] += size
            if size < 1024:
                if p.read_bytes().startswith(b'version https://git-lfs.github.com/spec/v1'):
                    raise ValueError(f'Git LFS pointer has no payload: {rel}')
    return selected, {'schema_version': 1, 'scope': 'runtime-only; no CKPT99 or historical runs',
                      'file_count': sum(p.is_file() and not p.is_symlink() for p in selected),
                      'symlink_count': links, 'bytes_by_group': dict(sorted(sizes.items())),
                      'total_file_bytes': sum(sizes.values()), 'station_assets': asset_paths,
                      'curobo_build_version': '0.8.0',
                      'excluded': ['Git metadata', 'old Python environments', 'video files',
                                   'task history and task registry', 'old motion approvals',
                                   'CKPT99', 'AnyGrasp', 'BundleSDF']}



class Progress:
    """Rate-limited terminal progress, including while streaming a large file."""

    def __init__(self, label, total):
        self.label = label
        self.total = max(total, 1)
        self.done = 0
        self.started = time.monotonic()
        self.last_print = self.started
        self.update(0, force=True)

    def update(self, amount, *, force=False, finished=False):
        self.done += amount
        now = time.monotonic()
        if not force and now - self.last_print < 1:
            return
        self.last_print = now
        elapsed = max(now - self.started, 0.001)
        rate = self.done / elapsed
        percent = 100.0 if finished else min(99.9, self.done / self.total * 100)
        if finished:
            eta = '00:00:00'
        elif rate:
            seconds = int(max(0, self.total - self.done) / rate)
            eta = f'{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}'
        else:
            eta = '--:--:--'
        filled = int(percent / 5)
        bar = '#' * filled + '-' * (20 - filled)
        line = (f'{self.label} [{bar}] {percent:5.1f}% | '
                f'{self.done / 1024**3:.2f}/{self.total / 1024**3:.2f} GiB | '
                f'{rate / 1024**2:.1f} MiB/s | 剩余约 {eta}')
        terminal = sys.stderr.isatty()
        print(('\r' if terminal else '') + line,
              end='\n' if finished or not terminal else '', file=sys.stderr, flush=True)


def compress_archive(command, destination, estimated_bytes):
    """Stream GNU tar through gzip without requiring pv or a temporary tar file."""
    progress = Progress('压缩（输入进度估算）', estimated_bytes)
    with destination.open('xb') as output:
        process = subprocess.Popen(command, stdout=subprocess.PIPE)
        try:
            # GNU tar still owns file selection, permissions and symlink semantics.
            with gzip.GzipFile(filename='', mode='wb', fileobj=output, compresslevel=6) as compressed:
                while chunk := process.stdout.read(1024 * 1024):
                    compressed.write(chunk)
                    progress.update(len(chunk))
            result = process.wait()
            if result:
                raise subprocess.CalledProcessError(result, command)
        finally:
            process.stdout.close()
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
    progress.update(0, force=True, finished=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Create a new .tar.gz archive outside the project; default only audits')
    parser.add_argument('--report', type=Path, help='Optionally save the audit JSON outside the project')
    args = parser.parse_args()
    print('正在检查部署文件和标定资源……', flush=True)
    selected, report = audit()
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    if args.report:
        dest = args.report.expanduser().resolve()
        if dest.is_relative_to(ROOT):
            raise ValueError('Report destination must be outside the source project')
        with dest.open('x') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write('\n')
    if not args.output:
        print('Audit only. No archive created; source files unchanged.')
        return
    output = args.output.expanduser().resolve()
    if output.is_relative_to(ROOT) or not output.name.endswith('.tar.gz'):
        raise ValueError('Use an external .tar.gz destination, outside the source project')
    if not output.parent.is_dir():
        raise ValueError('Create or mount the output parent directory first')
    destinations = [output, Path(str(output)+'.partial'), Path(str(output)+'.sha256'),
                    Path(str(output)+'.files.txt'), Path(str(output)+'.report.json')]
    if any(p.exists() for p in destinations):
        raise ValueError('Destination archive or sidecar already exists; choose a new filename')
    # Conservative: do not assume that weights and native libraries compress well.
    needed = int(report['total_file_bytes'] * 1.1) + 1024**3
    if shutil.disk_usage(output.parent).free < needed:
        raise ValueError(f'Insufficient free space; require at least {needed / 1024**3:.2f} GiB')
    names = [str(Path(ROOT.name) / p.relative_to(ROOT)) for p in sorted(selected)]
    if any('\n' in n for n in names):
        raise ValueError('Newlines in filenames are not supported by the readable manifest')
    # GNU tar retains relative symlinks, modes and executable bits. No dereferencing.
    with tempfile.TemporaryDirectory(prefix='enpire-runtime-list-') as td:
        manifest = Path(td) / 'files.nul'
        manifest.write_bytes(b''.join(os.fsencode(n)+b'\0' for n in names))
        # Account for tar headers and block padding; long-name records can add more.
        # This is explicitly an input-byte estimate, not compressed output size.
        estimated = 10240 + sum(
            512 + (((p.stat().st_size + 511) // 512) * 512
                   if p.is_file() and not p.is_symlink() else 0)
            for p in selected
        )
        compress_archive(
            ['tar', '-C', str(ROOT.parent), '--null', '--verbatim-files-from',
             '--no-recursion', '-cf', '-', '-T', str(manifest)],
            destinations[1], estimated,
        )
    destinations[1].rename(output)
    digest = hashlib.sha256()
    progress = Progress('SHA256 校验计算', output.stat().st_size)
    with output.open('rb') as f:
        for chunk in iter(lambda: f.read(8 * 1024**2), b''):
            digest.update(chunk)
            progress.update(len(chunk))
    progress.update(0, force=True, finished=True)
    destinations[2].write_text(f'{digest.hexdigest()}  {output.name}\n')
    destinations[3].write_text('\n'.join(names)+'\n')
    destinations[4].write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print(f'Created {output.name}, SHA256 sidecar, file list and audit report.')


if __name__ == '__main__':
    main()
