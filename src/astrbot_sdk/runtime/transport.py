"""Frame transports for the SDK protocol.

The protocol frames are self-delimiting JSON documents, so any ordered,
reliable byte or message channel can carry them. This module provides the
transports: stdio pipes for host-spawned local runners, asyncio streams for
the Host side of those pipes, and WebSocket connections for runners the
Host cannot spawn (remote machines, containers, future non-Python SDKs).
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import io
import os
import stat
import threading
from typing import Any, BinaryIO, Protocol

from ..errors import HostUnavailable
from ..protocol import MAX_FRAME_BYTES

# Runner stdin read strategy (ASTRBOT_SDK_STDIO_READER):
#   auto   - native non-blocking pipes on POSIX when stdio are pipes/sockets,
#            otherwise one long-lived reader thread (Windows anonymous pipes
#            cannot be read asynchronously, so Windows always uses the thread)
#   pipe   - same as auto (kept for explicit benchmarking)
#   thread - always use the dedicated reader thread
#   legacy - one asyncio.to_thread(readline) per frame (the original behaviour)
_READER_MODES = frozenset({"auto", "pipe", "thread", "legacy"})
# Frames the reader thread may read ahead of the event loop. Bounding the
# read-ahead keeps pipe backpressure towards the Host.
_READ_AHEAD_FRAMES = 32


def _reader_mode() -> str:
    mode = os.environ.get("ASTRBOT_SDK_STDIO_READER", "auto").strip().lower()
    return mode if mode in _READER_MODES else "auto"


def _is_pipe_or_socket(stream: Any) -> bool:
    try:
        mode = os.fstat(stream.fileno()).st_mode
    except (AttributeError, OSError, ValueError, io.UnsupportedOperation):
        return False
    return stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)


_oversized_line: bytes | None = None


def _oversized_frame() -> bytes:
    """Return a line longer than the frame limit so callers reject it."""
    global _oversized_line
    if _oversized_line is None:
        _oversized_line = b" " * (MAX_FRAME_BYTES + 1)
    return _oversized_line


class FrameTransport(Protocol):
    """Ordered, reliable frame channel used by runners and Host clients."""

    async def read(self) -> bytes | None:
        """Read the next frame payload; None means the channel is closed."""
        ...

    async def write(self, data: bytes) -> None:
        """Write one frame payload atomically."""
        ...

    async def close(self) -> None:
        """Close the channel; safe to call more than once."""
        ...

    async def wait_closed(self) -> None:
        """Wait until the channel is closed by either side."""
        ...

    @property
    def closed(self) -> bool:
        """Whether the channel is closed."""
        ...


class StdioTransport:
    """Runner-side transport over blocking binary file objects."""

    def __init__(self, reader: BinaryIO, writer: BinaryIO) -> None:
        """Wrap the stdin/stdout binary streams of the Runner process."""
        self._reader = reader
        self._writer = writer
        self._write_lock = asyncio.Lock()
        self._closed = asyncio.Event()
        self._mode: str | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        # POSIX native pipes, driven by the event loop's selector.
        self._pipe_reader: asyncio.StreamReader | None = None
        self._pipe_writer: asyncio.StreamWriter | None = None
        # Dedicated reader thread: lines are handed over in batches.
        self._lines: collections.deque[bytes] = collections.deque()
        self._slots = threading.BoundedSemaphore(_READ_AHEAD_FRAMES)
        self._waiter: asyncio.Future[None] | None = None
        self._signaled = False

    async def _start(self) -> None:
        loop = asyncio.get_running_loop()
        self._loop = loop
        mode = _reader_mode()
        if mode == "legacy":
            self._mode = "legacy"
            return
        if (
            mode in ("auto", "pipe")
            and os.name != "nt"
            and _is_pipe_or_socket(self._reader)
        ):
            try:
                await self._connect_pipes(loop)
            except (OSError, ValueError, NotImplementedError, RuntimeError):
                self._pipe_reader = None
                self._pipe_writer = None
            else:
                self._mode = "pipe"
                return
        self._mode = "thread"
        threading.Thread(
            target=self._read_lines,
            name="astrbot-sdk-stdin",
            daemon=True,
        ).start()

    async def _connect_pipes(self, loop: asyncio.AbstractEventLoop) -> None:
        reader = asyncio.StreamReader(limit=MAX_FRAME_BYTES + 1, loop=loop)
        await loop.connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(reader, loop=loop),
            self._reader,
        )
        self._pipe_reader = reader
        if _is_pipe_or_socket(self._writer):
            self._writer.flush()
            transport, protocol = await loop.connect_write_pipe(
                lambda: asyncio.streams.FlowControlMixin(loop=loop),
                self._writer,
            )
            # Pause as soon as anything is buffered: an awaited write() then
            # returns once the OS pipe holds the frame, like the blocking
            # write+flush did, without ever blocking the event loop.
            transport.set_write_buffer_limits(high=0)
            self._pipe_writer = asyncio.StreamWriter(transport, protocol, None, loop)

    def _read_lines(self) -> None:
        """Reader thread: block on stdin and hand lines to the event loop."""
        loop = self._loop
        assert loop is not None
        readline = self._reader.readline
        limit = MAX_FRAME_BYTES + 1
        while True:
            self._slots.acquire()
            try:
                line = readline(limit)
            except (OSError, ValueError):
                line = b""
            self._lines.append(line)
            # One wake-up per batch: lines read while a wake-up is pending
            # are drained by that same wake-up.
            if not self._signaled:
                self._signaled = True
                try:
                    loop.call_soon_threadsafe(self._wake)
                except RuntimeError:  # event loop already closed
                    return
            if not line:
                return

    def _wake(self) -> None:
        self._signaled = False
        waiter = self._waiter
        if waiter is not None and not waiter.done():
            waiter.set_result(None)

    async def read(self) -> bytes | None:
        if self._mode is None:
            await self._start()
        if self._mode == "pipe":
            assert self._pipe_reader is not None
            try:
                line = await self._pipe_reader.readline()
            except ValueError:  # longer than the limit; serve() rejects it
                return _oversized_frame()
        elif self._mode == "thread":
            while not self._lines:
                assert self._loop is not None
                self._waiter = self._loop.create_future()
                try:
                    await self._waiter
                finally:
                    self._waiter = None
            line = self._lines[0]
            if line:  # keep EOF queued so later reads also see it
                self._lines.popleft()
                self._slots.release()
        else:
            line = await asyncio.to_thread(
                self._reader.readline,
                MAX_FRAME_BYTES + 1,
            )
        if not line:
            self._closed.set()
            return None
        return line

    async def write(self, data: bytes) -> None:
        async with self._write_lock:
            writer = self._pipe_writer
            if writer is not None:
                if writer.transport.is_closing():
                    self._closed.set()
                    raise HostUnavailable("stdio transport is closed")
                try:
                    writer.write(data)
                    if writer.transport.get_write_buffer_size():
                        await writer.drain()
                except (BrokenPipeError, ConnectionError) as exc:
                    self._closed.set()
                    raise HostUnavailable("stdio transport is closed") from exc
                return
            try:
                self._writer.write(data)
                self._writer.flush()
            except (BrokenPipeError, ConnectionError) as exc:
                self._closed.set()
                raise HostUnavailable("stdio transport is closed") from exc

    async def close(self) -> None:
        self._closed.set()

    async def wait_closed(self) -> None:
        await self._closed.wait()

    @property
    def closed(self) -> bool:
        return self._closed.is_set()


class StreamTransport:
    """Host-side transport over asyncio subprocess streams."""

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Wrap the Runner process stdout/stdin asyncio streams."""
        self._reader = reader
        self._writer = writer
        self._write_lock = asyncio.Lock()
        self._closed = asyncio.Event()

    async def read(self) -> bytes | None:
        line = await self._reader.readline()
        if not line:
            self._closed.set()
            return None
        return line

    async def write(self, data: bytes) -> None:
        if self._writer.is_closing():
            raise HostUnavailable("stream transport is closed")
        try:
            async with self._write_lock:
                self._writer.write(data)
                await self._writer.drain()
        except (BrokenPipeError, ConnectionError) as exc:
            self._closed.set()
            raise HostUnavailable("stream transport is closed") from exc

    async def close(self) -> None:
        if not self._writer.is_closing():
            self._writer.close()
            with contextlib.suppress(BrokenPipeError, ConnectionError):
                await self._writer.wait_closed()
        self._closed.set()

    async def wait_closed(self) -> None:
        await self._closed.wait()

    @property
    def closed(self) -> bool:
        return self._closed.is_set()


class WebSocketTransport:
    """Transport over one WebSocket connection (either peer role).

    Each protocol frame travels as one WebSocket text message. Reads return
    None on a clean close and raise ``ConnectionClosedError`` on abnormal
    closure so callers can log the close code and reason.
    """

    def __init__(self, connection: Any) -> None:
        """Wrap one connected ``websockets`` client or server connection."""
        self._connection = connection
        self._write_lock = asyncio.Lock()
        self._closed = asyncio.Event()

    async def read(self) -> bytes | None:
        from websockets.exceptions import ConnectionClosed, ConnectionClosedOK

        try:
            message = await self._connection.recv()
        except ConnectionClosedOK:
            self._closed.set()
            return None
        except ConnectionClosed:
            self._closed.set()
            raise
        if isinstance(message, str):
            return message.encode("utf-8")
        return message

    async def write(self, data: bytes) -> None:
        from websockets.exceptions import ConnectionClosed

        try:
            async with self._write_lock:
                await self._connection.send(data.decode("utf-8"))
        except ConnectionClosed as exc:
            self._closed.set()
            raise HostUnavailable("websocket transport is closed") from exc

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            await self._connection.close()
        self._closed.set()

    async def wait_closed(self) -> None:
        # websockets completes the closing handshake in the background, so
        # this resolves even when no read loop is consuming the socket
        # (a second recv consumer would race the read loop).
        await self._connection.wait_closed()
        self._closed.set()

    @property
    def closed(self) -> bool:
        if self._closed.is_set():
            return True
        from websockets.protocol import State

        return self._connection.state is State.CLOSED
