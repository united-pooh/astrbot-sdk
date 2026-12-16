# IPC A/B results (pristine upstream 1af36db = base)

Interleaved, shuffled rounds; cell = median (speed-up vs base, bootstrap 95% CI).
base = upstream as-is · reader = reader thread / native pipes only · orjson = codec only · opt = both · opt-thread = Windows-style reader thread forced on POSIX · opt+uvloop = opt + uvloop Runner (POSIX)

## Local workstation (Windows 11, 32 cores)

### Windows 10 AMD64 · Python 3.13.15 · 5 rounds (interleaved, shuffled)

| metric | base | reader | orjson | opt |
|---|---|---|---|---|
| echo_p50_us | 506.1 | 411.6 (**1.23×**, 1.04–1.38) | 466.5 (**1.09×**, 0.94–1.20) | 410.1 (**1.23×**, 1.10–1.45) |
| echo_p99_us | 703.5 | 614.0 (**1.15×**, 1.09–1.19) | 681.6 (**1.03×**, 0.99–1.07) | 582.9 (**1.21×**, 1.16–1.25) |
| echo_c64_ops | 4,001.6 | 16,723.7 (**4.18×**, 3.98–4.77) | 4,413.9 (**1.10×**, 0.97–1.26) | 18,098.4 (**4.52×**, 4.30–5.16) |
| echo_c64_host_cpu_us_per_op | 150.5 | 53.7 (**2.80×**, 2.35–3.06) | 131.6 (**1.14×**, 0.89–1.25) | 48.7 (**3.09×**, 2.59–3.37) |
| stream_us_per_item | 224.6 | 169.6 (**1.32×**, 1.10–1.41) | 221.3 (**1.01×**, 0.96–1.08) | 186.1 (**1.21×**, 1.15–1.47) |
| cap_rpc_us | 234.3 | 178.4 (**1.31×**, 1.11–1.40) | 220.8 (**1.06×**, 0.99–1.15) | 190.8 (**1.23×**, 1.15–1.48) |

Round 2 (eager invocation start):

### Windows 10 AMD64 · Python 3.13.15 · 4 rounds (interleaved, shuffled)

| metric | base | opt | opt-noeager |
|---|---|---|---|
| echo_p50_us | 441.1 | 346.1 (**1.27×**, 1.25–1.31) | 363.9 (**1.21×**, 1.18–1.25) |
| echo_p99_us | 677.1 | 566.5 (**1.20×**, 1.14–1.22) | 584.3 (**1.16×**, 1.11–1.18) |
| echo_c64_ops | 4,630.4 | 19,318.3 (**4.17×**, 4.11–4.28) | 19,075.4 (**4.12×**, 4.05–4.23) |
| echo_c64_host_cpu_us_per_op | 123.0 | 49.8 (**2.47×**, 2.25–2.59) | 48.2 (**2.55×**, 2.32–2.68) |
| stream_us_per_item | 206.0 | 153.0 (**1.35×**, 1.31–1.37) | 150.8 (**1.37×**, 1.31–1.39) |
| cap_rpc_us | 214.1 | 157.7 (**1.36×**, 1.32–1.37) | 157.5 (**1.36×**, 1.34–1.39) |

## WSL2 Ubuntu on the same workstation (ran concurrently with the Windows run)

### Linux 6.6.87.2-microsoft-standard-WSL2 x86_64 · Python 3.13.18 · 5 rounds (interleaved, shuffled)

| metric | base | reader | orjson | opt | opt-thread | opt+uvloop |
|---|---|---|---|---|---|---|
| echo_p50_us | 579.8 | 453.0 (**1.28×**, 1.20–1.31) | 560.0 (**1.04×**, 0.95–1.09) | 428.6 (**1.35×**, 1.23–1.42) | 474.4 (**1.22×**, 1.14–1.27) | 372.5 (**1.56×**, 1.45–1.71) |
| echo_p99_us | 791.1 | 628.6 (**1.26×**, 1.17–1.29) | 767.2 (**1.03×**, 0.95–1.06) | 600.8 (**1.32×**, 1.22–1.37) | 655.2 (**1.21×**, 1.12–1.27) | 527.3 (**1.50×**, 1.39–1.54) |
| echo_c64_ops | 3,024.9 | 23,472.6 (**7.76×**, 6.81–8.30) | 3,138.1 (**1.04×**, 0.93–1.15) | 25,969.9 (**8.59×**, 7.72–9.18) | 13,408.1 (**4.43×**, 4.03–4.74) | 28,743.7 (**9.50×**, 8.65–10.16) |
| echo_c64_host_cpu_us_per_op | 197.3 | 40.8 (**4.83×**, 4.31–5.13) | 187.2 (**1.05×**, 0.95–1.14) | 37.5 (**5.26×**, 4.76–5.58) | 63.3 (**3.12×**, 2.85–3.31) | 34.2 (**5.76×**, 5.26–6.11) |
| stream_us_per_item | 280.1 | 211.5 (**1.32×**, 1.25–1.38) | 263.0 (**1.06×**, 1.00–1.11) | 198.6 (**1.41×**, 1.32–1.47) | 216.2 (**1.30×**, 1.23–1.35) | 172.0 (**1.63×**, 1.55–1.80) |
| cap_rpc_us | 293.0 | 212.2 (**1.38×**, 1.32–1.45) | 274.9 (**1.07×**, 1.03–1.14) | 204.8 (**1.43×**, 1.38–1.48) | 218.0 (**1.34×**, 1.29–1.41) | 173.2 (**1.69×**, 1.62–1.85) |

## GitHub Actions macOS runner

### Darwin 25.6.0 arm64 · Python 3.13.18 · 5 rounds (interleaved, shuffled)

| metric | base | reader | orjson | opt | opt-thread | opt+uvloop |
|---|---|---|---|---|---|---|
| echo_p50_us | 645.1 | 603.2 (**1.07×**, 1.00–1.37) | 667.2 (**0.97×**, 0.71–1.20) | 566.3 (**1.14×**, 1.06–1.42) | 530.2 (**1.22×**, 1.01–1.39) | 460.7 (**1.40×**, 1.27–1.60) |
| echo_p99_us | 1,319.6 | 1,242.0 (**1.06×**, 0.89–1.67) | 1,690.2 (**0.78×**, 0.48–1.26) | 1,267.1 (**1.04×**, 0.99–1.62) | 1,149.6 (**1.15×**, 0.89–1.43) | 944.8 (**1.40×**, 0.64–1.79) |
| echo_c64_ops | 3,554.4 | 15,577.6 (**4.38×**, 3.42–4.78) | 3,936.7 (**1.11×**, 0.93–1.31) | 16,307.8 (**4.59×**, 3.70–5.71) | 15,425.5 (**4.34×**, 3.37–4.69) | 19,279.5 (**5.42×**, 4.74–5.99) |
| echo_c64_host_cpu_us_per_op | 168.7 | 55.7 (**3.03×**, 2.43–3.18) | 146.5 (**1.15×**, 0.90–1.29) | 53.3 (**3.17×**, 2.54–3.76) | 57.5 (**2.93×**, 2.48–3.15) | 46.6 (**3.62×**, 3.10–4.06) |
| stream_us_per_item | 322.0 | 274.2 (**1.17×**, 1.03–1.47) | 305.1 (**1.06×**, 0.63–1.46) | 243.2 (**1.32×**, 1.07–1.61) | 269.4 (**1.20×**, 1.03–1.43) | 201.9 (**1.59×**, 1.26–1.91) |
| cap_rpc_us | 320.0 | 283.8 (**1.13×**, 0.97–1.50) | 322.1 (**0.99×**, 0.68–1.27) | 241.8 (**1.32×**, 1.05–1.69) | 290.0 (**1.10×**, 0.95–1.45) | 206.0 (**1.55×**, 1.32–1.98) |

## GitHub Actions Linux runner

### Linux 7.0.0-1020-azure x86_64 · Python 3.13.18 · 5 rounds (interleaved, shuffled)

| metric | base | reader | orjson | opt | opt-thread | opt+uvloop |
|---|---|---|---|---|---|---|
| echo_p50_us | 610.7 | 511.7 (**1.19×**, 1.03–1.24) | 583.4 (**1.05×**, 0.90–1.07) | 499.4 (**1.22×**, 1.06–1.28) | 491.6 (**1.24×**, 1.07–1.27) | 398.3 (**1.53×**, 1.31–1.61) |
| echo_p99_us | 666.3 | 590.4 (**1.13×**, 0.99–1.32) | 639.0 (**1.04×**, 0.92–1.22) | 579.7 (**1.15×**, 1.01–1.37) | 605.2 (**1.10×**, 0.97–1.38) | 500.6 (**1.33×**, 1.15–1.57) |
| echo_c64_ops | 2,882.3 | 11,549.4 (**4.01×**, 3.87–4.47) | 2,861.1 (**0.99×**, 0.96–1.11) | 12,636.1 (**4.38×**, 3.73–4.89) | 8,524.9 (**2.96×**, 2.80–3.30) | 13,670.7 (**4.74×**, 4.62–5.29) |
| echo_c64_host_cpu_us_per_op | 269.0 | 84.8 (**3.17×**, 2.35–3.50) | 266.3 (**1.01×**, 0.75–1.12) | 78.3 (**3.43×**, 2.55–3.79) | 113.2 (**2.38×**, 1.76–2.62) | 72.7 (**3.70×**, 2.75–4.09) |
| stream_us_per_item | 269.0 | 219.5 (**1.23×**, 1.02–1.27) | 248.5 (**1.08×**, 0.90–1.13) | 197.7 (**1.36×**, 1.13–1.39) | 206.0 (**1.31×**, 1.09–1.41) | 147.1 (**1.83×**, 1.52–1.85) |
| cap_rpc_us | 282.5 | 233.9 (**1.21×**, 1.02–1.24) | 258.2 (**1.09×**, 0.93–1.11) | 206.8 (**1.37×**, 1.16–1.39) | 215.7 (**1.31×**, 1.11–1.41) | 156.8 (**1.80×**, 1.53–1.85) |

## GitHub Actions Windows runner

### Windows 2025Server AMD64 · Python 3.13.18 · 5 rounds (interleaved, shuffled)

| metric | base | reader | orjson | opt |
|---|---|---|---|---|
| echo_p50_us | 627.3 | 516.8 (**1.21×**, 1.12–1.31) | 576.5 (**1.09×**, 1.05–1.15) | 525.2 (**1.19×**, 1.15–1.33) |
| echo_p99_us | 831.1 | 631.5 (**1.32×**, 1.19–1.42) | 779.4 (**1.07×**, 0.99–1.15) | 647.7 (**1.28×**, 0.90–1.43) |
| echo_c64_ops | 2,370.9 | 10,224.6 (**4.31×**, 4.11–4.51) | 2,455.9 (**1.04×**, 1.02–1.09) | 10,774.6 (**4.54×**, 4.44–4.75) |
| echo_c64_host_cpu_us_per_op | 196.2 | 85.7 (**2.29×**, 2.02–2.80) | 202.0 (**0.97×**, 0.86–1.20) | 82.3 (**2.38×**, 2.25–2.91) |
| stream_us_per_item | 278.6 | 214.4 (**1.30×**, 0.88–1.44) | 255.4 (**1.09×**, 1.07–1.21) | 196.0 (**1.42×**, 1.37–1.57) |
| cap_rpc_us | 283.6 | 217.4 (**1.30×**, 1.13–1.32) | 262.8 (**1.08×**, 1.06–1.12) | 201.4 (**1.41×**, 1.37–1.43) |

## Critical path / swimlane (local Windows traces)

## base · Windows

### phase `serial` — critical path

traces: 400 · e2e mean 509.5 µs · p50 495.6 µs · p99 751.4 µs

| # | critical-path step | meaning | mean µs | p50 µs | p99 µs | share |
|---|---|---|---|---|---|---|
| 1 | `gap: runner.rx.os[Request] → runner.rx[Request]` | reader thread → Runner loop hand-off | 73.6 | 71.3 | 123.0 | 14.4% |
| 2 | `gap: runner.rx.os[Ack] → runner.rx[Ack]` | reader thread → Runner loop hand-off | 71.8 | 71.6 | 120.8 | 14.1% |
| 3 | `gap: runner.write[Yield] → host.rx[Yield]` | pipe R→H + Host loop wake | 32.7 | 31.8 | 72.4 | 6.4% |
| 4 | `gap: runner.write[Response] → host.rx[Response]` | pipe R→H + Host loop wake | 31.9 | 31.6 | 62.5 | 6.3% |
| 5 | `gap: runner.decode[Ack] → runner.handler` | ack → handler resume | 31.3 | 29.1 | 59.1 | 6.1% |
| 6 | `gap: runner.decode[Request] → runner.task.start` | invocation task scheduling | 31.2 | 29.8 | 61.4 | 6.1% |
| 7 | `gap: host.invoke.start → host.encode[Request]` |  | 21.8 | 21.1 | 35.4 | 4.3% |
| 8 | `gap: runner.task.start → runner.handler` |  | 20.9 | 20.0 | 33.5 | 4.1% |
| 9 | `gap: host.decode[Yield] → host.yield.out` | Host queue → consumer wake | 18.2 | 17.6 | 30.9 | 3.6% |
| 10 | `host.write[Request]` |  | 15.6 | 15.1 | 29.8 | 3.1% |
| 11 | `runner.handler` |  | 14.7 | 13.3 | 64.3 | 2.9% |
| 12 | `host.write[Ack]` |  | 13.6 | 12.8 | 28.2 | 2.7% |
| 13 | `runner.write[Yield]` |  | 13.2 | 8.5 | 45.6 | 2.6% |
| 14 | `host.encode[Request]` |  | 12.9 | 12.0 | 28.9 | 2.5% |

lane utilization (busy share): `host:MainThread` 37%, `runner:MainThread` 43%, `runner:asyncio_0` 73%, `runner:asyncio_1` 74%, `runner:asyncio_2` 100%
Host loop × Runner loop: both_busy 1%, host_busy_runner_idle 36%, runner_busy_host_idle 42%, both_idle 20%

### phase `conc64` — critical path

traces: 2560 · e2e mean 15254.9 µs · p50 15183.9 µs · p99 17582.8 µs

| # | critical-path step | meaning | mean µs | p50 µs | p99 µs | share |
|---|---|---|---|---|---|---|
| 1 | `gap: host.write[Ack] → runner.rx.os[Ack]` | pipe H→R + reader wake | 7526.8 | 7611.7 | 9162.0 | 49.3% |
| 2 | `gap: host.write[Request] → runner.rx.os[Request]` | pipe H→R + reader wake | 7237.7 | 7179.4 | 9182.7 | 47.4% |
| 3 | `gap: runner.rx.os[Request] → runner.rx[Request]` | reader thread → Runner loop hand-off | 88.7 | 85.8 | 188.7 | 0.6% |
| 4 | `gap: runner.rx.os[Ack] → runner.rx[Ack]` | reader thread → Runner loop hand-off | 66.7 | 62.4 | 145.1 | 0.4% |
| 5 | `gap: runner.decode[Request] → runner.task.start` | invocation task scheduling | 45.3 | 42.3 | 126.9 | 0.3% |
| 6 | `gap: runner.decode[Ack] → runner.handler` | ack → handler resume | 43.1 | 40.6 | 87.0 | 0.3% |
| 7 | `gap: runner.write[Response] → host.rx[Response]` | pipe R→H + Host loop wake | 29.5 | 25.0 | 102.7 | 0.2% |
| 8 | `gap: runner.write[Yield] → host.rx[Yield]` | pipe R→H + Host loop wake | 22.2 | 18.4 | 67.7 | 0.1% |
| 9 | `gap: runner.task.start → runner.handler` |  | 18.8 | 17.3 | 37.7 | 0.1% |
| 10 | `runner.write[Yield]` |  | 17.6 | 16.8 | 47.0 | 0.1% |
| 11 | `gap: host.invoke.start → host.encode[Request]` |  | 16.4 | 14.8 | 36.8 | 0.1% |
| 12 | `gap: host.decode[Yield] → host.yield.out` | Host queue → consumer wake | 14.3 | 13.3 | 29.3 | 0.1% |
| 13 | `runner.handler` |  | 12.4 | 11.7 | 22.4 | 0.1% |
| 14 | `runner.write[Response]` |  | 12.4 | 8.8 | 43.8 | 0.1% |

lane utilization (busy share): `host:MainThread` 55%, `runner:MainThread` 96%, `runner:asyncio_0` 99%, `runner:asyncio_1` 99%, `runner:asyncio_2` 99%
Host loop × Runner loop: both_busy 52%, host_busy_runner_idle 3%, runner_busy_host_idle 44%, both_idle 0%

## opt · Windows

### phase `serial` — critical path

traces: 400 · e2e mean 478.0 µs · p50 467.8 µs · p99 671.0 µs

| # | critical-path step | meaning | mean µs | p50 µs | p99 µs | share |
|---|---|---|---|---|---|---|
| 1 | `gap: runner.rx.os[Request] → runner.rx[Request]` | reader thread → Runner loop hand-off | 70.9 | 69.7 | 115.0 | 14.8% |
| 2 | `gap: runner.rx.os[Ack] → runner.rx[Ack]` | reader thread → Runner loop hand-off | 70.4 | 69.0 | 127.8 | 14.7% |
| 3 | `gap: runner.write[Yield] → host.rx[Yield]` | pipe R→H + Host loop wake | 39.7 | 39.8 | 77.8 | 8.3% |
| 4 | `gap: runner.write[Response] → host.rx[Response]` | pipe R→H + Host loop wake | 39.3 | 38.2 | 74.3 | 8.2% |
| 5 | `gap: host.invoke.start → host.encode[Request]` |  | 24.6 | 22.7 | 44.8 | 5.1% |
| 6 | `gap: runner.task.start → runner.handler` |  | 22.0 | 20.4 | 43.1 | 4.6% |
| 7 | `gap: host.decode[Yield] → host.yield.out` | Host queue → consumer wake | 20.0 | 18.7 | 39.1 | 4.2% |
| 8 | `host.write[Request]` |  | 16.6 | 15.1 | 47.1 | 3.5% |
| 9 | `host.encode[Request]` |  | 15.8 | 14.9 | 25.0 | 3.3% |
| 10 | `host.write[Ack]` |  | 15.4 | 13.8 | 60.1 | 3.2% |
| 11 | `runner.handler` |  | 15.0 | 13.6 | 57.0 | 3.1% |
| 12 | `gap: runner.decode[Request] → runner.task.start` | invocation task scheduling | 13.5 | 12.9 | 26.1 | 2.8% |
| 13 | `gap: host.decode[Response] → host.invoke.end` |  | 12.1 | 11.7 | 22.0 | 2.5% |
| 14 | `gap: runner.decode[Ack] → runner.handler` | ack → handler resume | 11.9 | 11.3 | 27.0 | 2.5% |

lane utilization (busy share): `host:MainThread` 42%, `runner:MainThread` 35%, `runner:astrbot-sdk-stdin` 25%
Host loop × Runner loop: both_busy 0%, host_busy_runner_idle 42%, runner_busy_host_idle 35%, both_idle 22%

### phase `conc64` — critical path

traces: 8384 · e2e mean 4576.7 µs · p50 4467.2 µs · p99 6204.8 µs

| # | critical-path step | meaning | mean µs | p50 µs | p99 µs | share |
|---|---|---|---|---|---|---|
| 1 | `gap: host.write[Ack] → runner.rx.os[Ack]` | pipe H→R + reader wake | 1151.3 | 1117.1 | 2273.4 | 25.2% |
| 2 | `gap: host.write[Request] → runner.rx.os[Request]` | pipe H→R + reader wake | 870.4 | 809.7 | 2068.5 | 19.0% |
| 3 | `gap: runner.write[Response] → host.rx[Response]` | pipe R→H + Host loop wake | 473.1 | 455.3 | 1100.7 | 10.3% |
| 4 | `gap: runner.decode[Request] → runner.task.start` | invocation task scheduling | 442.8 | 426.9 | 998.7 | 9.7% |
| 5 | `gap: runner.decode[Ack] → runner.handler` | ack → handler resume | 367.7 | 342.8 | 860.0 | 8.0% |
| 6 | `gap: runner.rx.os[Ack] → runner.rx[Ack]` | reader thread → Runner loop hand-off | 319.8 | 213.4 | 953.2 | 7.0% |
| 7 | `gap: runner.write[Yield] → host.rx[Yield]` | pipe R→H + Host loop wake | 286.4 | 162.2 | 1042.1 | 6.3% |
| 8 | `gap: runner.rx.os[Request] → runner.rx[Request]` | reader thread → Runner loop hand-off | 270.3 | 190.3 | 1012.8 | 5.9% |
| 9 | `gap: host.decode[Response] → host.invoke.end` |  | 225.4 | 194.9 | 681.3 | 4.9% |
| 10 | `gap: host.decode[Yield] → host.yield.out` | Host queue → consumer wake | 89.0 | 47.6 | 515.4 | 1.9% |
| 11 | `gap: runner.task.start → runner.handler` |  | 11.9 | 9.7 | 36.5 | 0.3% |
| 12 | `gap: host.invoke.start → host.encode[Request]` |  | 9.7 | 8.4 | 25.3 | 0.2% |
| 13 | `host.encode[Request]` |  | 7.9 | 7.0 | 17.4 | 0.2% |
| 14 | `runner.handler` |  | 7.4 | 6.0 | 19.2 | 0.2% |

lane utilization (busy share): `host:MainThread` 90%, `runner:MainThread` 96%, `runner:astrbot-sdk-stdin` 66%
Host loop × Runner loop: both_busy 87%, host_busy_runner_idle 4%, runner_busy_host_idle 10%, both_idle 0%

## Round 2 on GitHub Actions (eager invocation start, full knob test matrix: 151 passed × 3 configs on every OS)

Finding: eager start is not a reliable win. On the CI Windows runner it cut 64-concurrency throughput by 24% (opt 3.35× vs opt-noeager 4.40×, CIs do not overlap), so it is now opt-in (ASTRBOT_SDK_EAGER_INVOKE=1), off by default.

### macOS

| metric | base | reader | orjson | opt | opt-noeager | opt-thread | opt+uvloop |
|---|---|---|---|---|---|---|---|
| echo_p50_us | 779.1 | 574.1 (**1.36×**, 0.83–1.78) | 720.3 (**1.08×**, 0.42–1.56) | 619.3 (**1.26×**, 0.55–1.80) | 775.6 (**1.00×**, 0.87–1.58) | 640.1 (**1.22×**, 0.71–1.60) | 617.3 (**1.26×**, 1.14–1.91) |
| echo_p99_us | 3,040.7 | 1,741.9 (**1.75×**, 1.24–2.88) | 2,660.6 (**1.14×**, 0.55–3.02) | 2,111.6 (**1.44×**, 0.56–2.38) | 2,264.3 (**1.34×**, 0.95–2.22) | 2,541.1 (**1.20×**, 0.54–1.97) | 1,935.2 (**1.57×**, 0.77–2.59) |
| echo_c64_ops | 2,822.1 | 10,436.0 (**3.70×**, 2.55–5.67) | 3,227.7 (**1.14×**, 0.79–1.72) | 11,977.5 (**4.24×**, 2.73–5.65) | 9,934.5 (**3.52×**, 2.70–4.81) | 9,591.2 (**3.40×**, 2.24–4.45) | 11,391.9 (**4.04×**, 2.15–5.68) |
| echo_c64_host_cpu_us_per_op | 204.2 | 82.3 (**2.48×**, 1.81–3.97) | 189.8 (**1.08×**, 0.71–1.75) | 73.4 (**2.78×**, 1.90–3.98) | 83.6 (**2.44×**, 1.92–3.49) | 92.7 (**2.20×**, 1.63–3.15) | 75.5 (**2.70×**, 1.61–3.87) |
| stream_us_per_item | 360.3 | 367.2 (**0.98×**, 0.69–1.55) | 318.9 (**1.13×**, 0.71–1.40) | 286.7 (**1.26×**, 0.77–1.52) | 287.2 (**1.25×**, 0.70–1.53) | 303.9 (**1.19×**, 0.73–1.37) | 247.2 (**1.46×**, 0.94–1.92) |
| cap_rpc_us | 371.0 | 319.0 (**1.16×**, 0.77–1.62) | 347.1 (**1.07×**, 0.64–1.59) | 330.3 (**1.12×**, 0.81–1.55) | 303.8 (**1.22×**, 0.86–1.69) | 286.7 (**1.29×**, 0.41–1.79) | 254.8 (**1.46×**, 0.78–2.01) |

### Linux

| metric | base | reader | orjson | opt | opt-noeager | opt-thread | opt+uvloop |
|---|---|---|---|---|---|---|---|
| echo_p50_us | 606.4 | 497.3 (**1.22×**, 1.03–1.26) | 543.2 (**1.12×**, 0.94–1.16) | 485.6 (**1.25×**, 1.05–1.31) | 495.1 (**1.22×**, 1.03–1.27) | 475.3 (**1.28×**, 1.07–1.32) | 387.1 (**1.57×**, 1.32–1.68) |
| echo_p99_us | 666.7 | 581.1 (**1.15×**, 1.00–1.40) | 614.9 (**1.08×**, 0.92–1.34) | 553.5 (**1.20×**, 1.05–1.48) | 568.8 (**1.17×**, 1.03–1.43) | 564.4 (**1.18×**, 1.01–1.44) | 484.2 (**1.38×**, 1.21–1.68) |
| echo_c64_ops | 2,840.3 | 10,848.4 (**3.82×**, 3.72–3.93) | 3,136.2 (**1.10×**, 1.08–1.20) | 12,608.8 (**4.44×**, 4.28–4.50) | 12,778.5 (**4.50×**, 4.01–4.56) | 8,297.8 (**2.92×**, 2.85–2.98) | 13,286.1 (**4.68×**, 4.56–4.77) |
| echo_c64_host_cpu_us_per_op | 264.0 | 90.0 (**2.93×**, 2.16–3.05) | 254.6 (**1.04×**, 0.76–1.10) | 79.0 (**3.34×**, 2.46–3.46) | 77.6 (**3.40×**, 2.50–3.52) | 118.8 (**2.22×**, 1.63–2.31) | 75.1 (**3.51×**, 2.58–3.68) |
| stream_us_per_item | 266.9 | 216.5 (**1.23×**, 1.03–1.27) | 241.3 (**1.11×**, 0.93–1.13) | 192.3 (**1.39×**, 1.16–1.42) | 192.1 (**1.39×**, 1.16–1.42) | 192.7 (**1.39×**, 1.16–1.42) | 145.9 (**1.83×**, 1.46–1.87) |
| cap_rpc_us | 277.3 | 241.3 (**1.15×**, 0.97–1.27) | 258.5 (**1.07×**, 0.90–1.10) | 221.7 (**1.25×**, 1.05–1.37) | 201.7 (**1.37×**, 1.16–1.40) | 202.2 (**1.37×**, 1.16–1.40) | 155.1 (**1.79×**, 1.49–1.85) |

### Windows

| metric | base | reader | orjson | opt | opt-noeager |
|---|---|---|---|---|---|
| echo_p50_us | 574.0 | 439.4 (**1.31×**, 1.29–1.32) | 507.2 (**1.13×**, 1.12–1.15) | 424.3 (**1.35×**, 1.34–1.37) | 427.1 (**1.34×**, 1.32–1.35) |
| echo_p99_us | 715.0 | 555.8 (**1.29×**, 1.26–1.31) | 643.2 (**1.11×**, 1.07–1.13) | 544.5 (**1.31×**, 1.28–1.35) | 592.6 (**1.21×**, 0.89–1.34) |
| echo_c64_ops | 2,554.9 | 7,680.1 (**3.01×**, 3.00–3.07) | 2,684.3 (**1.05×**, 1.03–1.06) | 8,557.4 (**3.35×**, 3.26–3.38) | 11,244.9 (**4.40×**, 4.09–4.45) |
| echo_c64_host_cpu_us_per_op | 204.1 | 113.7 (**1.79×**, 1.76–2.27) | 182.1 (**1.12×**, 1.01–1.46) | 95.9 (**2.13×**, 1.87–2.69) | 79.5 (**2.57×**, 2.37–3.24) |
| stream_us_per_item | 250.5 | 189.0 (**1.33×**, 1.28–1.33) | 232.7 (**1.08×**, 1.04–1.09) | 172.4 (**1.45×**, 1.41–1.46) | 173.3 (**1.45×**, 1.40–1.45) |
| cap_rpc_us | 256.9 | 195.5 (**1.31×**, 1.28–1.32) | 241.4 (**1.06×**, 1.03–1.07) | 180.5 (**1.42×**, 1.35–1.43) | 181.5 (**1.42×**, 1.37–1.44) |

## Swimlanes (local Windows, 64 concurrency, 1.5 ms window)

Gray = blocked waiting (idle). Light yellow = busy without a probe. For the upstream thread-pool threads (asyncio_N) the time spent waiting for a job in the pool is not probed, so they look busy although they mostly wait.

![upstream](swimlane-base-windows.png)

![optimized](swimlane-opt-windows.png)
