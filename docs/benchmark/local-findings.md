# Benchmark findings — 29 November 2026

**Source:** saved benchmark measurements. Numbers here are transcribed or calculated from saved `results.json` and `c50-r1.json` files, not fabricated benchmark reruns. Machine behavior can change with CPU load, Docker state and backend delays. The baseline used three services with `DELAY_MS=0`, `100` and `500`.

## Paired steady-state baseline (no simulated failure)

| Algorithm | Clients | Target time per run | Pairs | Python req/s (mean) | HAProxy req/s (mean) | Python failed (total) | HAProxy failed (total) | Source |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Round Robin | 50 | 60 s | 3 | 243.81 | 245.09 | 0 | 0 | `experiments/20261129_164527_fffd32` |
| Round Robin | 200 | 60 s | 3 | 842.98 | 754.45 | 0 | 0 | `experiments/20261129_165207_bafd9b` |
| Round Robin | 500 | 60 s | 3 | 938.32 | 990.95 | 432 | 1043 | `experiments/20261129_165851_f7d070` |
| Least Connections | 50 | 10 s | 1 | 831.09 | 725.20 | 0 | 0 | `experiments/20261129_180301_e90d41` |
| IP/Source Hash | 50 | 10 s | 1 | 94.56 | 93.09 | 0 | 0 | `experiments/20261129_180455_f1d8ca` |

All relative paths in the source column are within `results/benchmarks/`. At 500 concurrent Round Robin clients the saved `errors` categories show request timeouts; there is **no evidence these are a memory-exhaustion bug**. Do not interpret the 10-second single runs as equivalent to the 60-second three-repeat ones. The Least Connections workload heavily favored backend1; the local IP-hash test sent every successful request to backend3 for both implementations. One source IP does not measure hash fairness across distinct clients.

**Fairness caveat:** sessions use alternating Python/HAProxy process order but not an independent randomized experiment; hardware scheduling and backend behavior may vary, and the Python proxy logs per-request output. More repeated measurements and matched routed/failed-backend comparisons are needed for performance conclusions.

## Docker HAProxy failure and recovery (Round Robin, 50 clients)

| Trial | Health detection after stop command | Health recovery after restart command | Successful | Failed | Evidence |
|---|---:|---:|---:|---:|---|
| `docker-52739087/c50-r1.json` | 3.142 s | 1.221 s | 2,434 | 72 | 23 HTTP 502, 49 HTTP 503 |
| `docker-cad01793/c50-r1.json` | 2.340 s | 1.419 s | 2,426 | 70 | 23 HTTP 502, 47 HTTP 503, server trace enabled |

The second run's `haproxy_error_trace` records **23 HTTP 502s** associated with `backend2`, code `SH`, and **47 HTTP 503s** associated with `backend2`, code `SC`, after three connection retries. All 47 traced 503s were **accepted in the detecting phase** and completed in the DOWN phase. Thus the trace supports a transition-window explanation; it does **not** support a claim that HAProxy selected a known-DOWN server for new traffic. Backend2 received no successful requests during the wholly-DOWN window, and resumed serving after health was restored. The first run had 49 503s and no detailed error trace; do not apply the second run's exact per-request attribution to it.

The timeline is based on observed health state at roughly 100 ms intervals. The delay-to-detect includes elapsed time after command issuance (the command itself can take time). Errors during shutdown are **not zero** and must be reported.

## Previously published routed HAProxy-only evidence

`results/benchmarks/failure/routed-46245670337/` contains three network profiles (normal/delay/bandwidth), three algorithms, three concurrency levels, and three repetitions: **81 full 60-second HAProxy-only runs**. Mean/SD statistics and dashboards were generated for these experiments. This is **not** a matched Python-vs-HAProxy routed failure matrix; the Python load balancer, packet-capture proofs and final team report remain joint integration tasks.

## Dataset boundaries

- The ApacheBench 100-request legacy result, old 10-client experiments, recent 10-second smoke runs, new 60-second baselines, and routed HAProxy failure trials have **different measurement conditions and methods**. They must stay separately labeled.
- Existing historical runs are read-only evidence. Report generation should write new files rather than overwrite published results.
- The four preliminary PNG baseline plots in `results/benchmarks/reports/archived_original_20261129/` were generated from the 60-second Round Robin data; absence of other algorithm/load cells is expected until their full measurements are collected.
