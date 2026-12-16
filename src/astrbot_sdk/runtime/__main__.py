from __future__ import annotations

import argparse
import asyncio
import os
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from .stdio_server import serve_stdio_plugin
from .ws_runner import RUNNER_TOKEN_ENV, serve_ws_plugin


def _run(main: Coroutine[Any, Any, None]) -> None:
    """Run the Runner, on uvloop when it is installed (never on Windows).

    ASTRBOT_SDK_UVLOOP=0 forces the stdlib event loop.
    """
    if os.name != "nt" and os.environ.get("ASTRBOT_SDK_UVLOOP", "1").strip() != "0":
        try:
            import uvloop
        except ImportError:
            pass
        else:
            asyncio.run(main, loop_factory=uvloop.new_event_loop)
            return
    asyncio.run(main)


def main() -> None:
    """Run the AstrBot SDK plugin Runner CLI."""
    parser = argparse.ArgumentParser(prog="astrbot-sdk-runner")
    transport = parser.add_mutually_exclusive_group(required=True)
    transport.add_argument(
        "--stdio",
        action="store_true",
        help="Use the stdio transport (host-spawned runners)",
    )
    transport.add_argument(
        "--ws",
        metavar="URL",
        help="Dial out to the Host WebSocket listener (ws:// or wss://)",
    )
    parser.add_argument("--plugin-root", type=Path, required=True)
    args = parser.parse_args()
    if args.stdio:
        _run(serve_stdio_plugin(args.plugin_root))
        return
    _run(
        serve_ws_plugin(
            args.plugin_root,
            args.ws,
            token=os.environ.get(RUNNER_TOKEN_ENV),
        )
    )


if __name__ == "__main__":
    main()
