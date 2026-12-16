"""Interleaved A/B benchmark: pristine upstream build vs optimized build.

    python bench/ab.py setup --base-ref <commit>      # build the two venvs (uv)
    python bench/ab.py run --rounds 7                 # interleaved, shuffled
    python bench/ab.py trace                          # traced runs + analysis
    python bench/ab.py test                           # SDK test-suite, all reader modes

Control group: ``base`` is the upstream commit installed as-is. Every other
variant is the optimized build with runtime toggles, so each optimization is
also measured alone (ablation). Variants run in a fresh random order every
round so drift (thermal, background load) spreads over all of them.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import platform
import random
import shutil
import statistics
import subprocess
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
WORK = REPO / ".bench"
IS_WIN = os.name == "nt"

VARIANTS: list[tuple[str, str, dict[str, str]]] = [
    ("base", "base", {}),
    ("reader", "opt", {"ASTRBOT_SDK_ORJSON": "0", "ASTRBOT_SDK_UVLOOP": "0"}),
    ("orjson", "opt", {"ASTRBOT_SDK_STDIO_READER": "legacy", "ASTRBOT_SDK_UVLOOP": "0"}),
    ("opt", "opt", {"ASTRBOT_SDK_UVLOOP": "0"}),
    ("opt-noeager", "opt", {"ASTRBOT_SDK_UVLOOP": "0", "ASTRBOT_SDK_EAGER_INVOKE": "0"}),
]
if not IS_WIN:
    VARIANTS += [
        (
            "opt-thread",
            "opt",
            {"ASTRBOT_SDK_STDIO_READER": "thread", "ASTRBOT_SDK_UVLOOP": "0"},
        ),
        ("opt+uvloop", "opt", {}),
    ]

METRICS = [
    ("echo_p50_us", "lower"),
    ("echo_p99_us", "lower"),
    ("echo_c64_ops", "higher"),
    ("echo_c64_host_cpu_us_per_op", "lower"),
    ("stream_us_per_item", "lower"),
    ("cap_rpc_us", "lower"),
]


def venv_python(name: str) -> Path:
    venv = WORK / f"venv-{name}"
    return venv / ("Scripts/python.exe" if IS_WIN else "bin/python")


def sh(*cmd: object, **kw) -> subprocess.CompletedProcess:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def site_packages(py: Path) -> Path:
    out = subprocess.check_output(
        [str(py), "-c", "import sysconfig;print(sysconfig.get_paths()['purelib'])"],
        text=True,
    )
    return Path(out.strip())


def setup(args: argparse.Namespace) -> None:
    WORK.mkdir(exist_ok=True)
    base_src = WORK / "src-base"
    if base_src.exists():
        shutil.rmtree(base_src)
    data = subprocess.check_output(
        ["git", "-C", str(REPO), "archive", "--format=tar", args.base_ref]
    )
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(base_src, filter="data")
    test_deps = ["pytest>=8.4", "pytest-asyncio>=1.1", "starlette>=0.47"]
    for name in ("base", "opt"):
        venv = WORK / f"venv-{name}"
        if venv.exists():
            shutil.rmtree(venv)
        sh("uv", "venv", "--python", args.python, venv)
        py = venv_python(name)
        if name == "base":
            sh("uv", "pip", "install", "--python", py, base_src, *test_deps)
        else:
            sh("uv", "pip", "install", "--python", py, "-e", f"{REPO}[speedups,test]")
        sp = site_packages(py)
        shutil.copy(HERE / "astrbot_perftrace.py", sp / "astrbot_perftrace.py")
        (sp / "zzz_astrbot_perftrace.pth").write_text(
            "import astrbot_perftrace\n", encoding="utf-8"
        )
    print("setup done:", platform.platform(), args.python)


def child_env(extra: dict[str, str]) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("ASTRBOT_")}
    env.update(extra)
    return env


def bootstrap_ratio_ci(a: list[float], b: list[float], n: int = 2000) -> tuple[float, float]:
    rng = random.Random(7)
    ratios = []
    for _ in range(n):
        ra = [rng.choice(a) for _ in a]
        rb = [rng.choice(b) for _ in b]
        ratios.append(statistics.median(rb) / statistics.median(ra))
    ratios.sort()
    return ratios[int(0.025 * n)], ratios[int(0.975 * n)]


def run(args: argparse.Namespace) -> None:
    out_dir = WORK / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    variants = [v for v in VARIANTS if not args.only or v[0] in args.only]
    samples: dict[str, list[dict]] = {name: [] for name, _, _ in variants}
    rng = random.Random(args.seed)
    bench_args = [
        "--serial", args.serial, "--seconds", args.seconds,
        "--stream", 200, "--cap", 500, "--rounds-small", 3,
    ]
    for rnd in range(args.rounds):
        order = variants[:]
        rng.shuffle(order)
        for name, build, extra in order:
            tmp = out_dir / f"_{name}.json"
            sh(
                venv_python(build), HERE / "ipc_bench.py", "--json", tmp, *bench_args,
                env=child_env(extra), stdout=subprocess.DEVNULL,
            )
            samples[name].append(json.loads(tmp.read_text(encoding="utf-8")))
            tmp.unlink()
        print(f"round {rnd + 1}/{args.rounds} done", flush=True)

    host = f"{platform.system()} {platform.release()} {platform.machine()}"
    summary: dict = {"host": host, "python": samples["base"][0]["python"],
                     "rounds": args.rounds, "variants": {}, "raw": samples}
    lines = [f"### {host} · Python {summary['python']} · {args.rounds} rounds (interleaved, shuffled)", "",
             "| metric | " + " | ".join(n for n, _, _ in variants) + " |",
             "|---|" + "---|" * len(variants)]
    for metric, better in METRICS:
        base_vals = [s[metric] for s in samples["base"] if metric in s]
        if not base_vals:
            continue
        cells = []
        for name, _, _ in variants:
            vals = [s[metric] for s in samples[name] if metric in s]
            med = statistics.median(vals)
            entry = {"median": med, "values": vals}
            if name == "base":
                cells.append(f"{med:,.1f}")
            else:
                lo, hi = bootstrap_ratio_ci(base_vals, vals)
                ratio = med / statistics.median(base_vals)
                speed = ratio if better == "higher" else 1 / ratio
                ci = (lo, hi) if better == "higher" else (1 / hi, 1 / lo)
                entry.update(speedup=speed, ci95=ci)
                cells.append(f"{med:,.1f} (**{speed:.2f}×**, {ci[0]:.2f}–{ci[1]:.2f})")
            summary["variants"].setdefault(name, {})[metric] = entry
        lines.append(f"| {metric} | " + " | ".join(cells) + " |")
    md = "\n".join(lines)
    tag = args.tag or platform.system().lower()
    (out_dir / f"ab-{tag}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    (out_dir / f"ab-{tag}.md").write_text(md + "\n", encoding="utf-8")
    print(md)


def trace(args: argparse.Namespace) -> None:
    root = WORK / "traces"
    variants = [v for v in VARIANTS if v[0] in (args.only or ["base", "opt"])]
    for name, build, extra in variants:
        out = root / name
        if out.exists():
            shutil.rmtree(out)
        out.mkdir(parents=True)
        sh(
            venv_python(build), HERE / "ipc_bench.py", "--trace-dir", out,
            "--warmup", 200, "--serial", 400, "--concurrency", 64, "--seconds", 0.6,
            "--stream", 0, "--cap", 0,
            env=child_env(extra), stdout=subprocess.DEVNULL,
        )
        sh(sys.executable, HERE / "analyze.py", out, "--label", f"{name} · {platform.system()}")


def test(args: argparse.Namespace) -> None:
    py = venv_python("opt")
    for mode, orjson, eager in (("auto", "1", "1"), ("thread", "1", "0"), ("legacy", "0", "0")):
        if True:
            env = child_env({"ASTRBOT_SDK_STDIO_READER": mode, "ASTRBOT_SDK_ORJSON": orjson,
                             "ASTRBOT_SDK_EAGER_INVOKE": eager})
            sh(py, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", REPO / "tests",
               env=env, cwd=REPO)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("setup")
    p.add_argument("--base-ref", default="1af36db")
    p.add_argument("--python", default="3.13")
    p = sub.add_parser("run")
    p.add_argument("--rounds", type=int, default=7)
    p.add_argument("--serial", type=int, default=1500)
    p.add_argument("--seconds", type=float, default=2.0)
    p.add_argument("--seed", type=int, default=20261216)
    p.add_argument("--only", nargs="*")
    p.add_argument("--tag")
    p = sub.add_parser("trace")
    p.add_argument("--only", nargs="*")
    sub.add_parser("test")
    args = parser.parse_args()
    {"setup": setup, "run": run, "trace": trace, "test": test}[args.cmd](args)


if __name__ == "__main__":
    main()
