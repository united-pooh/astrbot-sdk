"""Critical-path aggregation and swimlanes for astrbot_perftrace output.

    python bench/analyze.py <trace-dir> [--label TEXT]

1. Critical path: every Host ``invoke`` span is the root of one trace tree
   (spans from both processes share the invocation id). Walking back from
   the root's end, each step takes the latest-ending span that finished
   before the current point; the time between two steps is a *gap* (pipe
   transit, wake-ups, queueing). Summing spans and gaps over all traces says
   where end-to-end time goes, i.e. what is worth optimizing.
2. Swimlanes: event-loop idle time comes from blocking selector/proactor
   waits; reader threads are idle while blocked in readline. Busy/idle per
   lane over the concurrent phase shows the bottleneck lane and the gaps
   where more work could run in parallel.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from collections import defaultdict
from pathlib import Path

CONTAINERS = {"invoke", "invocation", "idle", "rx.wait", "mark", "cap.call", "host.capability"}
EXPLAIN = {
    ("host.write", "runner.rx.os"): "pipe H→R + reader wake",
    ("host.write", "runner.rx"): "pipe H→R + Runner loop wake",
    ("runner.rx.os", "runner.rx"): "reader thread → Runner loop hand-off",
    ("runner.rx", "runner.decode"): "Runner loop → decode",
    ("runner.decode", "runner.task.start"): "invocation task scheduling",
    ("runner.decode", "runner.handler"): "ack → handler resume",
    ("runner.write", "host.rx"): "pipe R→H + Host loop wake",
    ("host.decode", "host.yield.out"): "Host queue → consumer wake",
    ("host.consumer", "host.encode"): "consumer → ack send",
}


def load(trace_dir: Path) -> list[tuple]:
    recs = []
    for path in sorted(trace_dir.glob("*.jsonl")):
        with path.open(encoding="utf-8") as fh:
            recs.extend(tuple(json.loads(line)) for line in fh)
    return recs


def side(lane: str) -> str:
    return lane.split(":", 1)[0]


def label(rec: tuple) -> str:
    tid, name, lane, t0, t1, attr = rec
    base = f"{side(lane)}.{name}"
    if name in ("encode", "decode", "write", "rx", "rx.os") and attr:
        return f"{base}[{attr}]"
    return base


def strip(lbl: str) -> str:
    return lbl.split("[", 1)[0]


def phases(recs: list[tuple]) -> dict[str, tuple[int, int]]:
    marks = {r[5]: r[3] for r in recs if r[1] == "mark"}
    out = {}
    for key, t in marks.items():
        if key.endswith(":start"):
            name = key[: -len(":start")]
            end = marks.get(f"{name}:end")
            if end is not None:
                out[name] = (t, end)
    return out


def critical_paths(recs: list[tuple], window: tuple[int, int]):
    by_trace: dict[str, list[tuple]] = defaultdict(list)
    roots = []
    for r in recs:
        if r[0] is None:
            continue
        if r[1] == "invoke":
            if window[0] <= r[3] and r[4] <= window[1] and r[5] != "error":
                roots.append(r)
        elif r[1] not in CONTAINERS:
            by_trace[r[0]].append(r)
    totals: dict[str, int] = defaultdict(int)
    per_trace: dict[str, list[int]] = defaultdict(list)
    e2e = []
    for root in roots:
        start, end = root[3], root[4]
        spans = sorted(
            (s for s in by_trace.get(root[0], ()) if start <= s[3] and s[4] <= end),
            key=lambda s: (s[4], s[3]),
        )
        cur, nxt = end, "host.invoke.end"
        contrib: dict[str, int] = defaultdict(int)
        for s in reversed(spans):
            if s[4] > cur:
                continue  # overlaps the step already on the path
            lbl = label(s)
            gap = cur - s[4]
            if gap:
                contrib[f"gap: {lbl} → {nxt}"] += gap
            if s[4] > s[3]:
                contrib[lbl] += s[4] - s[3]
            cur, nxt = s[3], lbl
        if cur > start:
            contrib[f"gap: host.invoke.start → {nxt}"] += cur - start
        e2e.append(end - start)
        for k, v in contrib.items():
            totals[k] += v
            per_trace[k].append(v)
    return roots, totals, per_trace, e2e


def describe(key: str) -> str:
    if not key.startswith("gap: "):
        return ""
    a, b = key[5:].split(" → ")
    return EXPLAIN.get((strip(a), strip(b)), "")


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    return values[min(len(values) - 1, int(q * (len(values) - 1) + 0.5))]


def table(totals, per_trace, e2e, top: int) -> tuple[str, list[dict]]:
    n = len(e2e) or 1
    whole = sum(e2e) or 1
    rows = []
    for key, total in sorted(totals.items(), key=lambda kv: -kv[1])[:top]:
        vals = per_trace[key] + [0] * (n - len(per_trace[key]))
        rows.append({
            "step": key,
            "what": describe(key),
            "mean_us": total / n / 1000,
            "p50_us": pct(vals, 0.5) / 1000,
            "p99_us": pct(vals, 0.99) / 1000,
            "share": total / whole,
        })
    lines = [
        f"traces: {len(e2e)} · e2e mean {sum(e2e) / n / 1000:.1f} µs · "
        f"p50 {pct(e2e, 0.5) / 1000:.1f} µs · p99 {pct(e2e, 0.99) / 1000:.1f} µs",
        "",
        "| # | critical-path step | meaning | mean µs | p50 µs | p99 µs | share |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        lines.append(
            f"| {i} | `{r['step']}` | {r['what']} | {r['mean_us']:.1f} | "
            f"{r['p50_us']:.1f} | {r['p99_us']:.1f} | {r['share']:.1%} |"
        )
    return "\n".join(lines), rows


def idle_masks(recs, window, lanes, res_ns=1000):
    n = (window[1] - window[0]) // res_ns + 1
    masks = {lane: bytearray(n) for lane in lanes}
    for r in recs:
        if r[1] not in ("idle", "rx.wait") or r[2] not in masks:
            continue
        a = max(r[3], window[0])
        b = min(r[4], window[1])
        if b <= a:
            continue
        i, j = (a - window[0]) // res_ns, (b - window[0]) // res_ns
        masks[r[2]][i:j] = b"\x01" * (j - i)
    return masks, n


def utilization(recs, window):
    lanes = sorted({r[2] for r in recs if r[1] in ("idle", "rx.wait")})
    masks, n = idle_masks(recs, window, lanes)
    util = {lane: 1 - masks[lane].count(1) / n for lane in lanes}
    overlap = {}
    host = next((l for l in lanes if l == "host:MainThread"), None)
    runner = next((l for l in lanes if l == "runner:MainThread"), None)
    if host and runner:
        both = (
            int.from_bytes(masks[host], "little")
            + 2 * int.from_bytes(masks[runner], "little")
        ).to_bytes(n, "little")
        overlap = {
            "both_busy": both.count(0) / n,
            "host_busy_runner_idle": both.count(2) / n,
            "runner_busy_host_idle": both.count(1) / n,
            "both_idle": both.count(3) / n,
        }
    return util, overlap


COLORS = {
    "encode": "#3b82f6", "decode": "#8b5cf6", "write": "#f59e0b", "handler": "#10b981",
    "consumer": "#14b8a6", "rx": "#ef4444", "rx.os": "#ef4444", "task.start": "#64748b",
    "yield.out": "#0ea5e9",
}


def swimlane_svg(recs, window, lanes, title):
    w, row, left = 1200, 34, 170
    span = window[1] - window[0]
    x = lambda t: left + (t - window[0]) / span * (w - left - 10)  # noqa: E731
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{row * len(lanes) + 50}" font-family="system-ui,sans-serif" font-size="11">',
             f'<text x="4" y="14" font-weight="600">{html.escape(title)}</text>']
    for i, lane in enumerate(lanes):
        y = 24 + i * row
        parts.append(f'<text x="4" y="{y + 18}">{html.escape(lane)}</text>')
        parts.append(f'<rect x="{left}" y="{y + 4}" width="{w - left - 10}" height="{row - 10}" fill="#fde68a" opacity="0.35"/>')
    index = {lane: i for i, lane in enumerate(lanes)}
    for r in recs:
        if r[2] not in index or r[4] < window[0] or r[3] > window[1]:
            continue
        y = 24 + index[r[2]] * row
        a, b = x(max(r[3], window[0])), x(min(r[4], window[1]))
        if r[1] in ("idle", "rx.wait"):
            parts.append(f'<rect x="{a:.1f}" y="{y + 4}" width="{max(b - a, 0.3):.1f}" height="{row - 10}" fill="#e5e7eb"/>')
        elif r[1] in COLORS:
            if b - a < 0.6:
                parts.append(f'<rect x="{a:.1f}" y="{y + 2}" width="0.8" height="{row - 6}" fill="{COLORS[r[1]]}"/>')
            else:
                parts.append(f'<rect x="{a:.1f}" y="{y + 6}" width="{b - a:.1f}" height="{row - 14}" fill="{COLORS[r[1]]}"><title>{html.escape(label(r))} {(r[4] - r[3]) / 1000:.1f}µs</title></rect>')
    legend = " ".join(f'<tspan fill="{c}">■</tspan> {n}' for n, c in COLORS.items() if n not in ("rx.os",))
    parts.append(f'<text x="{left}" y="{row * len(lanes) + 44}">{legend} <tspan fill="#9ca3af">■</tspan> idle (blocked waiting) <tspan fill="#f59e0b" opacity="0.5">■</tspan> busy, no probe</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("trace_dir", type=Path)
    parser.add_argument("--label", default="")
    parser.add_argument("--top", type=int, default=14)
    parser.add_argument("--window-us", type=int, default=1500)
    args = parser.parse_args()
    recs = load(args.trace_dir)
    ph = phases(recs)
    report = {"label": args.label, "phases": {}}
    md = [f"## {args.label}"]
    svgs = []
    for name, window in ph.items():
        roots, totals, per_trace, e2e = critical_paths(recs, window)
        text, rows = table(totals, per_trace, e2e, args.top)
        util, overlap = utilization(recs, window)
        report["phases"][name] = {"critical_path": rows, "utilization": util, "overlap": overlap,
                                  "traces": len(e2e), "throughput_ops": len(e2e) / ((window[1] - window[0]) / 1e9)}
        md += ["", f"### phase `{name}` — critical path", "", text, "", "lane utilization (busy share): "
               + ", ".join(f"`{k}` {v:.0%}" for k, v in util.items())]
        if overlap:
            md.append("Host loop × Runner loop: " + ", ".join(f"{k} {v:.0%}" for k, v in overlap.items()))
        if name.startswith("conc"):
            mid = (window[0] + window[1]) // 2
            win = (mid, mid + args.window_us * 1000)
            lanes = sorted({r[2] for r in recs if r[3] <= win[1] and r[4] >= win[0] and r[1] != "mark"},
                           key=lambda l: (not l.startswith("host"), l))
            svgs.append(swimlane_svg(recs, win, lanes, f"{args.label} — {name}, {args.window_us} µs window"))
    (args.trace_dir / "critical_path.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (args.trace_dir / "analysis.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    page = "<!doctype html><meta charset=utf-8><title>swimlane</title><body style='margin:12px'>" + "".join(svgs)
    (args.trace_dir / "swimlane.html").write_text(page, encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
