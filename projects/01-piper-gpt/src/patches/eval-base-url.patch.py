#!/usr/bin/env python3
"""Add custom base-url / api-key-env support to the Guava evaluation path.

WHY THIS EXISTS
---------------
`guava/scripts/collect_release.py` (data collection) accepts `--base-url` and
`--api-key-env` via `guava/llm/provider_settings.add_provider_arguments`, so a
teacher model hosted on a non-default OpenAI-compatible endpoint works out of
the box.

The benchmark/evaluation path does NOT: `guava/inference/benchmark_engine.py`
only exposes `--backend` (one of local/openrouter/openai/nvidia) and
`guava/inference/remote_eval_client.py` takes its endpoint from the hard-coded
`provider_settings.DEFAULTS[backend]` table.  There is therefore no way to run
the teacher baseline (or any other hosted model) against a custom endpoint.

This patch adds `--base-url` and `--api-key-env` to `benchmark_engine.py` and
threads them into `RemoteEvalClient`.  Defaults are unchanged, so existing
invocations behave exactly as before.

USAGE
-----
    python3 guava-patches/eval-base-url.patch.py /path/to/guava-release
    # optional: pass --dry-run to only check whether it would apply

Then evaluate a custom endpoint, e.g. the GPT-6 Astra teacher:

    export OPENROUTER_API_KEY=<key>
    .venv-eval/bin/python -m guava.inference.run_study \
      --provider openrouter --models gpt-6-astra \
      --base-url https://api.jucodex.com/v1 \
      --api-key-env OPENROUTER_API_KEY \
      --episodes 30 --seed 42 --output runs/gpt6-base

NOTE: `--base-url` must include the `/v1` suffix; the provider appends only
`/chat/completions`.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

# ---------------------------------------------------------------- edits

ENGINE_MARKER = "--model-revision', default=None)"
ENGINE_ARGS_OLD = """    ap.add_argument('--model-revision', default=None)
"""
ENGINE_ARGS_NEW = """    ap.add_argument('--model-revision', default=None)
    # Custom hosted-endpoint overrides (defaults preserve the original behaviour).
    ap.add_argument('--base-url', default=None,
                    help='Override the hosted endpoint for --backend openrouter/openai '
                         '(must include the trailing /v1).')
    ap.add_argument('--api-key-env', default=None,
                    help='Override the environment variable holding the API key.')
"""

ENGINE_CALL_OLD = "        client = RemoteEvalClient(args.backend, args.model)\n"
ENGINE_CALL_NEW = ("        client = RemoteEvalClient(args.backend, args.model,\n"
                   "                                 base_url=args.base_url,\n"
                   "                                 api_key_env=args.api_key_env)\n")

ENGINE_ENDPOINT_OLD = ("          'endpoint':DEFAULTS[args.backend][0] if args.backend != 'local' "
                       "else 'http://127.0.0.1:8000/v1',\n")
ENGINE_ENDPOINT_NEW = ("          'endpoint':(args.base_url or DEFAULTS[args.backend][0]) "
                       "if args.backend != 'local' else 'http://127.0.0.1:8000/v1',\n")

CLIENT_OLD = """    def __init__(self, backend, model):
        endpoint, key_env, _ = DEFAULTS[backend]
        if not os.environ.get(key_env):
            raise RuntimeError(f'{key_env} is missing')
"""
CLIENT_NEW = """    def __init__(self, backend, model, base_url=None, api_key_env=None):
        endpoint, key_env, _ = DEFAULTS[backend]
        # Explicit overrides let a hosted model live on a custom OpenAI-compatible
        # endpoint; when omitted the built-in provider table is used verbatim.
        if base_url:
            endpoint = base_url
        if api_key_env:
            key_env = api_key_env
        if not os.environ.get(key_env):
            raise RuntimeError(f'{key_env} is missing')
"""

# --- run_study.py: expose the flags on the user-facing launcher
STUDY_ARG_OLD = """    p.add_argument('--provider', choices=('openrouter', 'openai', 'local', 'nvidia'), default='openrouter',
                   help='Provider for all selected models; use local for Hugging Face/vLLM.')
"""
STUDY_ARG_NEW = """    p.add_argument('--provider', choices=('openrouter', 'openai', 'local', 'nvidia'), default='openrouter',
                   help='Provider for all selected models; use local for Hugging Face/vLLM.')
    p.add_argument('--base-url', default=None,
                   help='Override the hosted endpoint for a non-local provider '
                        '(include the trailing /v1).')
    p.add_argument('--api-key-env', default=None,
                   help='Override the environment variable holding the API key.')
"""

STUDY_PLAN_OLD = """                                        seed_base=args.seed_bases[task], provider=args.provider, prompt_profile=args.prompt_profile)
                        + ['--grasp', args.grasp, '--graspgen-url', args.graspgen_url]
"""
STUDY_PLAN_NEW = """                                        seed_base=args.seed_bases[task], provider=args.provider, prompt_profile=args.prompt_profile,
                                        base_url=args.base_url, api_key_env=args.api_key_env)
                        + ['--grasp', args.grasp, '--graspgen-url', args.graspgen_url]
"""

# --- study_protocols.py: propagate through episode_command
PROTO_SIG_OLD = "def episode_command(python, study, model, task, mode, episodes, cap, output, catalog=None, seed_base=None, provider='openrouter', prompt_profile='auto'):"
PROTO_SIG_NEW = ("def episode_command(python, study, model, task, mode, episodes, cap, output, catalog=None, seed_base=None,\n"
                 "                   provider='openrouter', prompt_profile='auto', base_url=None, api_key_env=None):")

PROTO_TAIL_OLD = """    if spec['frame'] == 'table-aligned':
        cmd += ['--table-frame']
    return cmd
"""
PROTO_TAIL_NEW = """    if spec['frame'] == 'table-aligned':
        cmd += ['--table-frame']
    # Optional hosted-endpoint override (ignored by local/self-hosted serving).
    if base_url:
        cmd += ['--base-url', str(base_url)]
    if api_key_env:
        cmd += ['--api-key-env', str(api_key_env)]
    return cmd
"""

EDITS = [
    ("guava/inference/benchmark_engine.py", ENGINE_ARGS_OLD, ENGINE_ARGS_NEW, "add CLI flags"),
    ("guava/inference/benchmark_engine.py", ENGINE_CALL_OLD, ENGINE_CALL_NEW, "pass flags to client"),
    ("guava/inference/benchmark_engine.py", ENGINE_ENDPOINT_OLD, ENGINE_ENDPOINT_NEW, "record effective endpoint"),
    ("guava/inference/remote_eval_client.py", CLIENT_OLD, CLIENT_NEW, "accept overrides"),
    ("guava/inference/run_study.py", STUDY_ARG_OLD, STUDY_ARG_NEW, "add CLI flags"),
    ("guava/inference/run_study.py", STUDY_PLAN_OLD, STUDY_PLAN_NEW, "forward to episode_command"),
    ("guava/inference/study_protocols.py", PROTO_SIG_OLD, PROTO_SIG_NEW, "extend signature"),
    ("guava/inference/study_protocols.py", PROTO_TAIL_OLD, PROTO_TAIL_NEW, "emit override flags"),
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", type=Path, help="Path to the guava-release checkout")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    repo = args.repo.resolve()
    if not (repo / "guava/inference/benchmark_engine.py").is_file():
        print(f"ERROR: {repo} does not look like a guava-release checkout", file=sys.stderr)
        return 2

    # ---- verify every edit against the pristine text before touching anything
    texts: dict[Path, str] = {}
    plans: list[tuple[Path, str, str, str]] = []
    for rel, old, new, label in EDITS:
        path = repo / rel
        if path not in texts:
            texts[path] = path.read_text()
        txt = texts[path]
        n = txt.count(old)
        if n != 1:
            print(f"ERROR: [{label}] expected exactly 1 occurrence of the anchor in {rel}, found {n}.",
                  file=sys.stderr)
            if n == 0 and new.split("\n")[1].strip() and new.split("\n")[1].strip() in txt:
                print("       (it looks like this patch was already applied)", file=sys.stderr)
            return 1
        plans.append((path, old, new, label))

    if args.dry_run:
        print("dry-run OK: all anchors matched, nothing written.")
        for path, _o, _n, label in plans:
            print(f"  would edit {path.relative_to(repo)}  ({label})")
        return 0

    # ---- backup once per file, then apply
    for path in texts:
        backup = path.with_suffix(path.suffix + ".pre-baseurl-patch")
        if not backup.exists():
            shutil.copy2(path, backup)
            print(f"backup -> {backup.relative_to(repo)}")

    for path, old, new, label in plans:
        txt = path.read_text()
        if txt.count(old) != 1:
            print(f"ERROR: {path.relative_to(repo)} changed underneath us; aborting.", file=sys.stderr)
            return 1
        path.write_text(txt.replace(old, new, 1))
        print(f"patched {path.relative_to(repo)}  ({label})")

    # ---- syntax check
    import py_compile
    for path in texts:
        try:
            py_compile.compile(str(path), doraise=True, cfile=str(path) + ".pyc-check")
        except py_compile.PyCompileError as exc:
            print(f"ERROR: syntax check failed for {path.relative_to(repo)}:\n{exc}", file=sys.stderr)
            return 1
        finally:
            Path(str(path) + ".pyc-check").unlink(missing_ok=True)
    print(f"OK: patched {len(texts)} files, all compile.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())