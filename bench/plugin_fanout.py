#!/usr/bin/env python3
"""数 AstrBot 插件，算一条消息在 Core 里产生多少次插件调用、多少条/秒会打满通信。

在跑 AstrBot 的机器上执行（只用标准库，Python 3.9+，只读不写）：

    curl -fsSL https://raw.githubusercontent.com/united-pooh/astrbot-sdk/perf/ipc-critical-path/bench/plugin_fanout.py | python3 -
    python3 plugin_fanout.py --root ~/AstrBot          # 自动找不到时手动指定 AstrBot 目录
    python3 plugin_fanout.py --ab .bench/results/ab-darwin.json   # 换成 bench/ab.py 在本机的实测容量

依据（AstrBot codex/sdk-plugin-bridge 分支 eabeb98，2026-12-16；主线 f63c52c 还没有 SDK 桥）：
- 事件总线给每条消息开一个任务，消息之间不设并发上限；
- 一条消息内，命中的 handler 与各阶段钩子按顺序 await：同一条消息同一时刻最多 1 个插件调用；
- 进程内（老式）插件直接调用，不走通信；SDK 插件（metadata 里 runtime.api: sdk）各自一个
  Runner 进程，经 stdio 通信：handler 一次 invoke 带一次回复是 4 帧，钩子、工具各 2 帧；
- 所有 SDK 插件共用 Core 的一个事件循环。
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path

# Apple M4 / Python 3.13。invoke = 一次带一次回复的 handler 调用（4 帧），rpc = 一次 2 帧往返。
# 「实测」来自 M4 上的测量；「估算」= GitHub macOS 机器实测 ÷ 它与 M4 的速度比（原版吞吐 7.8k/3.55k = 2.19）。
CAPACITY = {
    "上游原版": {"invoke_per_s": 7_800, "invoke_us": 304, "rpc_us": 145, "host_us": 77,
             "src": "M4 实测；Core 开销估算"},
    "优化版": {"invoke_per_s": 35_700, "invoke_us": 267, "rpc_us": 109, "host_us": 24,
            "src": "按 CI macOS 实测换算到 M4，估算"},
    "优化版+uvloop": {"invoke_per_s": 39_300, "invoke_us": 176, "rpc_us": 77, "host_us": 23,
                   "src": "M4 原型实测；Core 开销估算"},
}

# 老式插件的装饰器（astrbot.api.event.filter）→ 类别
LEGACY_HOOKS = {
    "on_llm_request": "llm", "on_llm_response": "llm", "on_waiting_llm_request": "llm",
    "on_agent_begin": "llm", "on_agent_done": "llm",
    "on_using_llm_tool": "tool", "on_llm_tool_respond": "tool",
    "on_decorating_result": "reply", "after_message_sent": "reply",
    "llm_tool": "tool_def",
    "on_astrbot_loaded": "life", "on_platform_loaded": "life", "on_plugin_error": "life",
    "on_plugin_loaded": "life", "on_plugin_unloaded": "life",
}
# SDK 插件的钩子（astrbot_sdk.hooks）→ 类别
SDK_HOOKS = {
    "llm_request": "llm", "llm_response": "llm", "waiting_llm_request": "llm",
    "agent_start": "llm", "agent_end": "llm",
    "before_tool_call": "tool", "after_tool_call": "tool",
    "before_message_send": "reply", "after_message_send": "reply",
    "plugin_error": "life", "plugin_loaded": "life", "plugin_unloaded": "life",
}
KINDS = ("command", "all_msg", "maybe_msg", "llm", "tool", "reply", "tool_def", "life")
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "tests", "test", "docs", "site-packages"}


# ---------------------------------------------------------------- 找 AstrBot
def _running_cwds() -> list[Path]:
    """Working directories of running AstrBot processes (macOS / Linux)."""
    try:
        ps = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return []
    out = []
    for line in ps.splitlines():
        low = line.lower()
        if "plugin_fanout" in low or not ("astrbot" in low or re.search(r"python[0-9.]*\s+(\S*/)?main\.py", low)):
            continue
        pid = line.strip().split(None, 1)[0]
        cwd = None
        try:
            cwd = os.readlink(f"/proc/{pid}/cwd")
        except OSError:
            try:
                r = subprocess.run(["lsof", "-a", "-p", pid, "-d", "cwd", "-Fn"],
                                   capture_output=True, text=True, timeout=5).stdout
                cwd = next((l[1:] for l in r.splitlines() if l.startswith("n")), None)
            except Exception:
                pass
        if cwd:
            out.append(Path(cwd))
    return out


def find_roots(explicit: str | None) -> list[Path]:
    if explicit:
        return [Path(explicit).expanduser().resolve()]
    home = Path.home()
    cands = [Path(p) for p in [os.environ.get("ASTRBOT_ROOT")] if p] + _running_cwds() + [
        home / ".astrbot", home / "AstrBot", home / "astrbot", home / "Documents" / "AstrBot",
        home / "Desktop" / "AstrBot", home / "projects" / "AstrBot", Path("/opt/AstrBot"), Path("/AstrBot"),
    ]

    def roots_of(paths):
        found, seen = [], set()
        for c in paths:
            for r in (c, c.parent):
                try:
                    st = (r / "data" / "plugins").stat()  # 按 inode 去重：macOS 默认不分大小写
                except OSError:
                    continue
                if stat.S_ISDIR(st.st_mode) and (st.st_dev, st.st_ino) not in seen:
                    seen.add((st.st_dev, st.st_ino))
                    found.append(r.resolve())
        return found

    roots = roots_of(cands)
    if not roots:  # 浅层扫一遍家目录（最多 4 层）
        walked = []
        for base, dirs, files in os.walk(home):
            rel = Path(base).relative_to(home).parts
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and d != "Library"
                       and (not d.startswith(".") or d == ".astrbot")] if len(rel) < 4 else []
            if Path(base).name == "data" and "cmd_config.json" in files:
                walked.append(Path(base).parent)
        roots = roots_of(walked)
    return roots


def disabled_plugins(root: Path) -> set[str] | None:
    """Plugin directory names switched off in the dashboard, or None if unknown."""
    for db in sorted((root / "data").glob("data_v*.db"), reverse=True):
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            rows = con.execute("SELECT value FROM preferences WHERE key = 'inactivated_plugins'").fetchall()
            con.close()
        except sqlite3.Error:
            continue
        if not rows:
            return None
        names: set[str] = set()
        for (raw,) in rows:
            try:
                val = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
            except ValueError:
                continue
            if isinstance(val, dict):
                val = val.get("val") or []
            for path in val if isinstance(val, list) else []:
                parts = str(path).split(".")
                if "plugins" in parts and parts.index("plugins") + 1 < len(parts):
                    names.add(parts[parts.index("plugins") + 1])
        return names
    return None


def bridge_present(root: Path) -> bool | None:
    """Whether this AstrBot can run SDK plugins out of process (None: cannot tell)."""
    pats = ["astrbot/core/star/sdk_bridge", "*/lib/python*/site-packages/astrbot/core/star/sdk_bridge",
            ".venv/lib/python*/site-packages/astrbot/core/star/sdk_bridge"]
    if any(next(root.glob(p), None) for p in pats):
        return True
    if (root / "astrbot" / "core" / "star").is_dir() or next(root.glob(".venv/lib/python*/site-packages/astrbot/core/star"), None):
        return False
    return None


# ---------------------------------------------------------------- 扫插件
def _deco(node: ast.expr) -> tuple[str, str, ast.expr] | None:
    func = node.func if isinstance(node, ast.Call) else node
    if isinstance(func, ast.Attribute):
        v = func.value
        owner = v.id if isinstance(v, ast.Name) else v.attr if isinstance(v, ast.Attribute) else ""
        return owner, func.attr, node
    if isinstance(func, ast.Name):
        return "", func.id, node
    return None


def _classify(is_sdk: bool, decos: list[tuple[str, str, ast.expr]]) -> tuple[str | None, str | None]:
    attrs = {a for _o, a, _n in decos}
    if is_sdk:
        hook = next((a for a in attrs if a in SDK_HOOKS), None)
        if hook:
            return SDK_HOOKS[hook], hook
        if "command" in attrs:
            return "command", None
        if "message" in attrs:
            node = next(n for _o, a, n in decos if a == "message")
            has_regex = isinstance(node, ast.Call) and any(k.arg == "regex" for k in node.keywords)
            return ("maybe_msg" if has_regex else "all_msg"), None
        if "tool" in attrs:
            return "tool_def", None
        return None, None
    hook = next((a for a in attrs if a in LEGACY_HOOKS), None)
    if hook:
        return LEGACY_HOOKS[hook], hook
    if "command" in attrs:  # filter.command 与 <指令组>.command
        return "command", None
    if attrs & {"regex", "custom_filter"}:
        return "maybe_msg", None
    if "event_message_type" in attrs or "platform_adapter_type" in attrs:
        return "all_msg", None
    return None, None


def scan_plugin(path: Path) -> dict:
    meta = path / "metadata.yaml"
    text = meta.read_text(encoding="utf-8", errors="replace") if meta.exists() else ""
    is_sdk = bool(re.search(r"^\s*api:\s*['\"]?sdk['\"]?\s*(#.*)?$", text, re.M))
    counts = dict.fromkeys(KINDS, 0)
    hooks: dict[str, int] = {}
    for py in path.rglob("*.py"):
        if any(part in SKIP_DIRS for part in py.relative_to(path).parts):
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8", errors="replace"))
        except (SyntaxError, ValueError):
            continue
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.decorator_list:
                kind, hook = _classify(is_sdk, [d for d in map(_deco, fn.decorator_list) if d])
                if kind:
                    counts[kind] += 1
                if hook:
                    hooks[hook] = hooks.get(hook, 0) + 1
    return {"name": path.name, "sdk": is_sdk, "handlers": counts, "hooks": hooks}


# ---------------------------------------------------------------- 模型
def message_calls(p: dict, scenario: str, cmd_target: str | None, tool_calls: int) -> tuple[int, int]:
    """(handler invokes, hook calls) one message causes in plugin p."""
    h = p["handlers"]
    invokes, hooks = h["all_msg"], 0
    if scenario == "command":
        invokes += 1 if p["name"] == cmd_target else 0
        hooks += h["reply"]
    elif scenario == "llm":
        hooks += h["llm"] + h["reply"] + tool_calls * h["tool"]
    return invokes, hooks


def saturation(active: list[dict], scenario: str, cmd_target: str | None, tool_calls: int, cap: dict) -> dict:
    per = {p["name"]: message_calls(p, scenario, cmd_target, tool_calls) for p in active}
    sdk = [p for p in active if p["sdk"]]
    units = {p["name"]: per[p["name"]][0] + 0.5 * per[p["name"]][1] for p in sdk}  # 1 次 invoke = 1，钩子 = 0.5
    busy = {n: u for n, u in units.items() if u}
    t_us = sum(per[n][0] * cap["invoke_us"] + per[n][1] * cap["rpc_us"] for n in busy)
    if not busy:
        return {"per": per, "frames": 0, "t_us": 0.0, "limit": None}
    worst = max(busy, key=busy.get)
    plugin_limit = cap["invoke_per_s"] / busy[worst]
    core_limit = 1e6 / (cap["host_us"] * sum(busy.values()))
    limit = min(plugin_limit, core_limit)
    return {
        "per": per, "frames": sum(4 * per[n][0] + 2 * per[n][1] for n in busy), "t_us": t_us,
        "limit": limit, "plugin_limit": plugin_limit, "core_limit": core_limit,
        "bottleneck": f"插件 {worst} 的通道" if plugin_limit <= core_limit else "Core 事件循环",
        "inflight_at_limit": limit * t_us / 1e6, "rate_for_64": 64e6 / t_us,
        "core_cpu_per_100": 100 * cap["host_us"] * sum(busy.values()) / 1e6,
    }


def load_capacity(ab_path: str | None) -> dict:
    if not ab_path:
        return CAPACITY
    v = json.loads(Path(ab_path).read_text(encoding="utf-8")).get("variants", {})
    cap = {}
    for label, key in (("上游原版", "base"), ("优化版", "opt"), ("优化版+uvloop", "opt+uvloop")):
        if key in v:
            cap[label] = {"invoke_per_s": v[key]["echo_c64_ops"]["median"], "invoke_us": v[key]["echo_p50_us"]["median"],
                          "rpc_us": v[key]["cap_rpc_us"]["median"], "host_us": v[key]["echo_c64_host_cpu_us_per_op"]["median"],
                          "src": f"本机实测（{Path(ab_path).name}）"}
    return cap or CAPACITY


def fmt(x: float) -> str:
    return f"{x:,.0f}" if x >= 100 else f"{x:,.1f}" if x >= 10 else f"{x:,.2f}"


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", help="AstrBot 目录（含 data/plugins）")
    ap.add_argument("--ab", help="bench/ab.py 生成的 ab-*.json，用本机实测容量代替 M4 数据")
    ap.add_argument("--tool-calls", type=int, default=1, help="LLM 场景每条消息的工具调用次数（默认 1）")
    ap.add_argument("--json", help="结果另存为 JSON")
    args = ap.parse_args()

    roots = find_roots(args.root)
    if not roots or not (roots[0] / "data" / "plugins").is_dir():
        print("没找到 AstrBot 目录（要有 data/plugins）。用 --root 指定，例如 --root ~/AstrBot")
        sys.exit(1)
    root = roots[0]
    off = disabled_plugins(root)
    plugins = [scan_plugin(d) for d in sorted((root / "data" / "plugins").iterdir())
               if d.is_dir() and not d.name.startswith((".", "_"))]
    for p in plugins:
        p["enabled"] = off is None or p["name"] not in off
    active = [p for p in plugins if p["enabled"]]
    sdk = [p for p in active if p["sdk"]]
    bridge = bridge_present(root)
    caps = load_capacity(args.ab)

    print(f"AstrBot 目录：{root}" + (f"（另有候选：{', '.join(map(str, roots[1:]))}）" if roots[1:] else ""))
    print("SDK 桥：" + {True: "有（SDK 插件各开一个 Runner 进程，走 stdio）",
                       False: "没有（这个 AstrBot 不会把 SDK 插件拉成独立进程）",
                       None: "看不出（打包版或 pip 安装）"}[bridge])
    print(f"插件：共 {len(plugins)} 个，启用 {len(active)} 个"
          + ("" if off is not None else "（没读到开关状态，按全部启用算）")
          + f"；其中 SDK 插件 {len(sdk)} 个，进程内插件 {len(active) - len(sdk)} 个")
    print()
    print("| 插件 | 类型 | 指令 | 每条消息都触发 | 按正则/条件触发 | LLM 钩子 | 工具钩子 | 回复钩子 | 提供的工具 |")
    print("|---|---|--:|--:|--:|--:|--:|--:|--:|")
    for p in active:
        h = p["handlers"]
        print(f"| {p['name']} | {'SDK' if p['sdk'] else '进程内'} | {h['command']} | {h['all_msg']} | {h['maybe_msg']} "
              f"| {h['llm']} | {h['tool']} | {h['reply']} | {h['tool_def']} |")

    sdk_cmd = sorted((p for p in sdk if p["handlers"]["command"]),
                     key=lambda p: -(p["handlers"]["all_msg"] + 0.5 * p["handlers"]["reply"]))
    any_cmd = sdk_cmd or [p for p in active if p["handlers"]["command"]]
    cmd_target = any_cmd[0]["name"] if any_cmd else None
    scenarios = [("plain", "群里一条普通消息（没 @ 机器人、不是指令）", None)]
    if cmd_target:
        scenarios.append(("command", f"一条指令，由 {cmd_target} 回复 1 次", cmd_target))
    scenarios.append(("llm", f"一次 LLM 对话（回复 1 次，工具调用 {args.tool_calls} 次）", None))

    report = {"root": str(root), "bridge": bridge, "plugins": plugins, "capacity": caps, "scenarios": {}}
    print()
    print("## 一条消息会产生几个调用")
    print()
    print("| 场景 | 进程内调用 | 跨进程调用 | stdio 帧 | 同一条消息同时在途 |")
    print("|---|--:|--:|--:|--:|")
    first = next(iter(caps.values()))
    for key, title, target in scenarios:
        r = saturation(active, key, target, args.tool_calls, first)
        inproc = sum(sum(r["per"][p["name"]]) for p in active if not p["sdk"])
        ipc = sum(sum(r["per"][p["name"]]) for p in sdk)
        print(f"| {title} | {inproc} | {ipc} | {r['frames']} | {'≤ 1（按顺序执行）' if inproc + ipc else '0'} |")
    print()
    print("## 每秒多少条会打满通信")
    print()
    if not sdk:
        print("没有启用的 SDK 插件：所有插件都在 Core 进程里直接调用，一条消息 0 次 stdio 通信，")
        print("「64 并发吞吐」这类通信上限对你不适用。能处理多少条看 Core 流水线、平台限速和 LLM。")
    else:
        print("| 场景 | " + " | ".join(caps) + " |")
        print("|---|" + "--:|" * len(caps))
        rows = {}
        for key, title, target in scenarios:
            cells = []
            for label, cap in caps.items():
                r = saturation(active, key, target, args.tool_calls, cap)
                rows.setdefault(key, {})[label] = r
                cells.append("不经过通信" if r["limit"] is None else f"**{fmt(r['limit'])} 条/秒**（卡在{r['bottleneck']}）")
            print(f"| {title} | " + " | ".join(cells) + " |")
        print()
        print("## 并发数怎么来（Little 定律：同时在途 = 每秒条数 × 每条消息花在通信上的时间）")
        print()
        label = next(iter(caps))
        print(f"以「{label}」为例：")
        print()
        print("| 场景 | 每条消息的通信时间 | 100 条/秒时在途 | 1,000 条/秒时在途 | 打满时在途 | 要凑满 64 个在途需要 | Core 每 100 条/秒耗的 CPU |")
        print("|---|--:|--:|--:|--:|--:|--:|")
        for key, title, _t in scenarios:
            r = rows[key][label]
            if r["limit"] is None:
                print(f"| {title} | 0 | 0 | 0 | 0 | — | 0 |")
                continue
            print(f"| {title} | {fmt(r['t_us'])} µs | {fmt(100 * r['t_us'] / 1e6)} | {fmt(1000 * r['t_us'] / 1e6)} "
                  f"| {fmt(r['inflight_at_limit'])} | {fmt(r['rate_for_64'])} 条/秒（超过打满点，只会排队） "
                  f"| {r['core_cpu_per_100']:.1%} 核 |")
        for key in rows:
            report["scenarios"][key] = {k: {kk: vv for kk, vv in v.items() if kk != "per"} for k, v in rows[key].items()}
    print()
    print("算法：每个 SDK 插件的通道每秒能处理 C 次 invoke（M4 实测：原版 7.8k，优化版+uvloop 39.3k），钩子按半次算；")
    print("一条消息让插件 i 做 kᵢ 次，它的上限是 C ÷ kᵢ；所有 SDK 插件共用 Core 的事件循环，")
    print("每次 invoke 花 Core h µs CPU，上限是 1,000,000 ÷ (h × Σkᵢ)。打满 = 两者取小。")
    print("容量来源：" + "；".join(f"{k}：{v['src']}" for k, v in caps.items()))
    print("没算进去的：Core 流水线本身（日志、数据库、平台收发）、平台限速、LLM 延迟。它们通常比通信先到顶。")
    print("回复要发到平台、等平台返回才 ack，这段时间插件调用一直挂着：它抬高在途数，不占通信容量。")
    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
