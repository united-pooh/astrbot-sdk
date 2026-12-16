"""Cross-process span tracer for the SDK stdio IPC path (benchmark-only).

Installed into a benchmark venv's site-packages together with a ``.pth``
file, so it also loads inside Runner subprocesses. It only activates when
``ASTRBOT_PERFTRACE_DIR`` is set (the benchmark passes it to the Runner via
the client's extra env). Everything is monkeypatched from the outside, so the
same probes apply to the pristine upstream build and to the optimized one.

Records: [trace_id, name, lane, t0_ns, t1_ns, attr] with time.perf_counter_ns,
which is one system-wide clock on Windows (QPC), Linux (CLOCK_MONOTONIC) and
macOS (mach absolute time), so Host and Runner timestamps are comparable.
"""

from __future__ import annotations

import atexit
import contextvars
import json
import os
import threading
import time

now = time.perf_counter_ns
REC: list[tuple] = []
_ROLE = "?"
_installed = False
_frame_ctx: contextvars.ContextVar[tuple[str, str] | None] = contextvars.ContextVar(
    "perftrace_frame", default=None
)
_capture: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar(
    "perftrace_capture", default=None
)
_invocation: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "perftrace_invocation", default=None
)
_pending_rx: list[int] = []  # loop-side receive times, consumed by decode
_os_rx: list[int] = []  # reader-thread receive times, consumed by decode
_os_rx_lock = threading.Lock()


def _lane() -> str:
    return f"{_ROLE}:{threading.current_thread().name}"


def mark(label: str) -> None:
    t = now()
    REC.append((None, "mark", _lane(), t, t, label))


def _flush(out_dir: str) -> None:
    path = os.path.join(out_dir, f"{_ROLE}-{os.getpid()}.jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        for rec in REC:
            fh.write(json.dumps(rec))
            fh.write("\n")


class _ReaderProxy:
    """Wraps the Runner's stdin to timestamp when each line left the OS."""

    def __init__(self, raw):
        self._raw = raw

    def readline(self, *args):
        t0 = now()
        line = self._raw.readline(*args)
        t1 = now()
        REC.append((None, "rx.wait", _lane(), t0, t1, ""))
        with _os_rx_lock:
            _os_rx.append(t1)
        return line

    def __getattr__(self, name):
        return getattr(self._raw, name)


class _TracedAgen:
    def __init__(self, agen, name, trace_id=None, capture=None):
        self._agen = agen
        self._name = name
        self._tid = trace_id
        self._capture = capture
        self._t_first = None
        self._t_out = None

    def __aiter__(self):
        return self

    async def __anext__(self):
        t0 = now()
        if self._t_first is None:
            self._t_first = t0
        elif self._t_out is not None and self._name == "host":
            REC.append((self._tid, "consumer", _lane(), self._t_out, t0, ""))
        token = _capture.set(self._capture) if self._capture is not None else None
        try:
            item = await self._agen.__anext__()
        except StopAsyncIteration:
            self._finish(t0)
            raise
        except BaseException:
            self._finish(t0, "error")
            raise
        finally:
            if token is not None:
                _capture.reset(token)
            if self._tid is None and self._capture:
                self._tid = self._capture[0]
        t1 = now()
        if self._name == "host":
            REC.append((self._tid, "yield.out", _lane(), t1, t1, ""))
            self._t_out = t1
        else:
            REC.append((self._tid, "handler", _lane(), t0, t1, ""))
        return item

    def _finish(self, t0, attr=""):
        t1 = now()
        if self._name == "host" and self._t_first is not None:
            REC.append((self._tid, "invoke", _lane(), self._t_first, t1, attr))
        elif self._name != "host":
            REC.append((self._tid, "handler", _lane(), t0, t1, attr or "end"))

    async def aclose(self):
        return await self._agen.aclose()

    async def athrow(self, *args):
        return await self._agen.athrow(*args)

    async def asend(self, value):
        return await self._agen.asend(value)


def install(role: str, out_dir: str) -> None:
    global _ROLE, _installed
    if _installed:
        return
    _installed = True
    _ROLE = role
    os.makedirs(out_dir, exist_ok=True)
    atexit.register(_flush, out_dir)

    import selectors

    import astrbot_sdk.runtime.loader as ld
    import astrbot_sdk.runtime.stdio_client as cli
    import astrbot_sdk.runtime.stdio_server as srv
    import astrbot_sdk.runtime.transport as tr

    # -- codec ------------------------------------------------------------
    def wrap_encode(orig):
        def encode_frame(frame):
            t0 = now()
            out = orig(frame)
            t1 = now()
            ftype = type(frame).__name__.removesuffix("Frame")
            REC.append((frame.id, "encode", _lane(), t0, t1, ftype))
            _frame_ctx.set((frame.id, ftype))
            cap = _capture.get()
            if cap is not None and not cap:
                cap.append(frame.id)
            return out

        return encode_frame

    def wrap_decode(orig):
        def decode_frame(data):
            t0 = now()
            frame = orig(data)
            t1 = now()
            ftype = type(frame).__name__.removesuffix("Frame")
            lane = _lane()
            if _pending_rx:
                t = _pending_rx.pop(0)
                REC.append((frame.id, "rx", lane, t, t, ftype))
            with _os_rx_lock:
                t_os = _os_rx.pop(0) if _os_rx else None
            if t_os is not None:
                REC.append((frame.id, "rx.os", lane, t_os, t_os, ftype))
            REC.append((frame.id, "decode", lane, t0, t1, ftype))
            return frame

        return decode_frame

    for mod in (srv, cli):
        mod.encode_frame = wrap_encode(mod.encode_frame)
        mod.decode_frame = wrap_decode(mod.decode_frame)

    # -- transports -------------------------------------------------------
    for cls in (tr.StdioTransport, tr.StreamTransport):
        orig_write = cls.write
        orig_read = cls.read

        async def write(self, data, _orig=orig_write):
            ctx = _frame_ctx.get()
            t0 = now()
            await _orig(self, data)
            t1 = now()
            tid, ftype = ctx if ctx else (None, "")
            REC.append((tid, "write", _lane(), t0, t1, ftype))

        async def read(self, _orig=orig_read):
            line = await _orig(self)
            if line:
                _pending_rx.append(now())
            return line

        cls.write = write
        cls.read = read

    orig_init = tr.StdioTransport.__init__

    def stdio_init(self, reader, writer):
        orig_init(self, _ReaderProxy(reader), writer)

    tr.StdioTransport.__init__ = stdio_init

    # -- runner invocation and handler steps -------------------------------
    orig_run = srv.StdioPluginServer._run_invocation

    async def _run_invocation(self, frame, acknowledgements):
        t0 = now()
        REC.append((frame.id, "task.start", _lane(), t0, t0, ""))
        _invocation.set(frame.id)
        try:
            await orig_run(self, frame, acknowledgements)
        finally:
            REC.append((frame.id, "invocation", _lane(), t0, now(), ""))

    srv.StdioPluginServer._run_invocation = _run_invocation

    orig_invoke = ld.LoadedPlugin.invoke

    def plugin_invoke(self, handler_id, *args, **kwargs):
        return _TracedAgen(
            orig_invoke(self, handler_id, *args, **kwargs),
            "runner",
            trace_id=_invocation.get(),
        )

    ld.LoadedPlugin.invoke = plugin_invoke

    orig_cap = srv.StdioPluginServer._invoke_host_capability

    async def _invoke_host_capability(self, *args, **kwargs):
        cap: list[str] = []
        token = _capture.set(cap)
        t0 = now()
        try:
            return await orig_cap(self, *args, **kwargs)
        finally:
            _capture.reset(token)
            REC.append((cap[0] if cap else None, "cap.call", _lane(), t0, now(), ""))

    srv.StdioPluginServer._invoke_host_capability = _invoke_host_capability

    orig_host_cap = cli.StdioPluginClient._handle_runner_request

    async def _handle_runner_request(self, frame):
        t0 = now()
        try:
            return await orig_host_cap(self, frame)
        finally:
            REC.append((frame.id, "host.capability", _lane(), t0, now(), ""))

    cli.StdioPluginClient._handle_runner_request = _handle_runner_request

    # -- host invocation root span -------------------------------------------
    orig_client_invoke = cli.StdioPluginClient.invoke

    def client_invoke(self, handler_id, *args, **kwargs):
        return _TracedAgen(
            orig_client_invoke(self, handler_id, *args, **kwargs),
            "host",
            capture=[],
        )

    cli.StdioPluginClient.invoke = client_invoke

    # -- event loop idle time (blocking selector/proactor waits) ----------
    def wrap_select(orig):
        def select(self, timeout=None):
            t0 = now()
            result = orig(self, timeout)
            if timeout is None or timeout > 0:
                REC.append((None, "idle", _lane(), t0, now(), ""))
            return result

        return select

    for klass in list(vars(selectors).values()):
        if (
            isinstance(klass, type)
            and issubclass(klass, selectors.BaseSelector)
            and "select" in klass.__dict__
            and not getattr(klass.__dict__["select"], "__isabstractmethod__", False)
        ):
            klass.select = wrap_select(klass.__dict__["select"])
    if os.name == "nt":
        from asyncio import windows_events

        windows_events.IocpProactor.select = wrap_select(
            windows_events.IocpProactor.select
        )


def _autoinstall() -> None:
    out_dir = os.environ.get("ASTRBOT_PERFTRACE_DIR")
    if out_dir and os.environ.get("ASTRBOT_PERFTRACE_ROLE", "runner") == "runner":
        install("runner", out_dir)


_autoinstall()
