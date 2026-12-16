"""Stdio IPC benchmark for one SDK build: the interpreter running this file.

Uses only public SDK APIs (StdioPluginClient as the Host), so the same script
measures the pristine upstream build and the optimized build. Runtime toggles
(ASTRBOT_SDK_*) in this process's environment are forwarded to the Runner.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLUGIN = HERE / "plugin"


def make_event():
    from astrbot_sdk.events import (
        UMO,
        IncomingMessage,
        MessageEvent,
        MessageType,
        PlatformInfo,
        Sender,
    )
    from astrbot_sdk.message_components import Plain
    from astrbot_sdk.messages import MessageChain

    return MessageEvent(
        umo=UMO("platform-1", MessageType.PRIVATE, "user-1"),
        platform=PlatformInfo("platform-1", "webchat"),
        message=IncomingMessage(
            id="message-1",
            chain=MessageChain(Plain("hello benchmark")),
            sender=Sender("user-1", "Moon"),
            timestamp=datetime.now(UTC),
            type=MessageType.PRIVATE,
        ),
    )


def pct(values: list[float], q: float) -> float:
    values = sorted(values)
    if not values:
        return float("nan")
    k = (len(values) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


async def run(args: argparse.Namespace) -> dict:
    from astrbot_sdk.capabilities import CapabilityGrant, CapabilitySet
    from astrbot_sdk.runtime import StdioPluginClient

    env = {k: v for k, v in os.environ.items() if k.startswith("ASTRBOT_SDK_")}
    if args.trace_dir:
        import astrbot_perftrace

        astrbot_perftrace.install("host", args.trace_dir)
        env["ASTRBOT_PERFTRACE_DIR"] = args.trace_dir
        mark = astrbot_perftrace.mark
    else:

        def mark(label: str) -> None:
            return None

    async def capability(grant, operation, payload):
        return {"text": "ok"}

    client = StdioPluginClient(
        PLUGIN, capability_handler=capability, env=env, timeout=120
    )
    grants = CapabilitySet([CapabilityGrant("llm.generate", {"providers": ["default"]})])
    await client.start(granted_capabilities=grants)
    event = make_event()

    async def echo() -> None:
        async for _ in client.invoke("bench_echo", event):
            pass

    out: dict = {}
    try:
        for _ in range(args.warmup):
            await echo()

        mark("serial:start")
        lat = []
        for _ in range(args.serial):
            t0 = time.perf_counter_ns()
            await echo()
            lat.append((time.perf_counter_ns() - t0) / 1000)
        mark("serial:end")
        out["echo_p50_us"] = pct(lat, 0.5)
        out["echo_p90_us"] = pct(lat, 0.9)
        out["echo_p99_us"] = pct(lat, 0.99)

        for conc in args.concurrency:
            deadline = time.perf_counter() + args.seconds
            done = 0

            async def worker() -> None:
                nonlocal done
                while time.perf_counter() < deadline:
                    await echo()
                    done += 1

            mark(f"conc{conc}:start")
            t0 = time.perf_counter()
            cpu0 = time.process_time()
            await asyncio.gather(*(worker() for _ in range(conc)))
            elapsed = time.perf_counter() - t0
            host_cpu = time.process_time() - cpu0
            mark(f"conc{conc}:end")
            out[f"echo_c{conc}_ops"] = done / elapsed
            out[f"echo_c{conc}_host_cpu_us_per_op"] = host_cpu / max(done, 1) * 1e6

        if args.stream:
            mark("stream:start")
            per = []
            for _ in range(args.rounds_small):
                t0 = time.perf_counter_ns()
                async for _ in client.invoke("bench_stream", event, n=args.stream):
                    pass
                per.append((time.perf_counter_ns() - t0) / 1000 / args.stream)
            mark("stream:end")
            out["stream_us_per_item"] = statistics.median(per)

        if args.cap:
            mark("cap:start")
            per = []
            for _ in range(args.rounds_small):
                async for result in client.invoke("bench_cap", event, n=args.cap):
                    per.append(int(result.message.text) / 1000 / args.cap)
            mark("cap:end")
            out["cap_rpc_us"] = statistics.median(per)
    finally:
        await client.close()
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--warmup", type=int, default=300)
    parser.add_argument("--serial", type=int, default=2000)
    parser.add_argument("--concurrency", type=int, nargs="*", default=[64])
    parser.add_argument("--seconds", type=float, default=2.0)
    parser.add_argument("--stream", type=int, default=200)
    parser.add_argument("--cap", type=int, default=500)
    parser.add_argument("--rounds-small", type=int, default=5)
    parser.add_argument("--trace-dir")
    parser.add_argument("--json")
    args = parser.parse_args()
    result = asyncio.run(run(args))
    result["python"] = platform.python_version()
    result["platform"] = f"{platform.system()} {platform.machine()}"
    text = json.dumps(result)
    if args.json:
        Path(args.json).write_text(text, encoding="utf-8")
    print(text)
    sys.stdout.flush()


if __name__ == "__main__":
    main()
