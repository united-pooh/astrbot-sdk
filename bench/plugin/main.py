import time

from astrbot_sdk import MessageEvent, Star, on


class BenchPlugin(Star):
    @on.command("bench_echo")
    async def bench_echo(self, event: MessageEvent):
        # The common plugin shape: one reply, acknowledged by the Host pipeline.
        yield event.plain_result("ok")

    @on.command("bench_stream")
    async def bench_stream(self, event: MessageEvent, n: int = 100):
        # Many yields: each one waits for the Host acknowledgement (streaming).
        for i in range(n):
            yield event.plain_result(str(i))

    @on.command("bench_cap")
    async def bench_cap(self, event: MessageEvent, n: int = 200):
        # Plugin -> Host capability RPCs, timed inside the Runner.
        t0 = time.perf_counter_ns()
        for _ in range(n):
            await self.context._invoke_capability(
                "llm.generate", "generate", {"prompt": "x"}
            )
        yield event.plain_result(str(time.perf_counter_ns() - t0))
