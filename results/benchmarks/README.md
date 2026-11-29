# Load Balancer Benchmark Results

## Baseline 01 — Round Robin

Date: 2026-11-29
Tool: ApacheBench (ab)
Environment: Local Ubuntu machine
Requests: 100
Concurrency: 10
Protocol: HTTP
Connection reuse: Disabled (ApacheBench default)

### Backend configuration

| Backend | Port | Artificial delay |
|---|---|---|
| backend1 | 9001 | 0 ms |
| backend2 | 9002 | 100 ms |
| backend3 | 9003 | 500 ms |

### Results

| Metric | Python LB | HAProxy |
|---|---:|---:|
| Port | 8080 | 8081 |
| Completed requests | 100 | 100 |
| Failed requests | 0 | 0 |
| Duration (s) | 2.259 | 2.234 |
| Throughput (req/s) | 44.26 | 44.77 |
| Mean observed latency (ms) | 202 | 201 |
| p50 (ms) | 103 | 102 |
| p95 (ms) | 505 | 504 |
| p99 (ms) | 511 | 507 |

### Observations

Both implementations completed all 100 requests.

HAProxy achieved approximately 1.15% higher throughput
in this preliminary experiment.

The intentionally delayed backends influence latency
significantly, so this result does not establish overall
load-balancer performance.

### Limitations

- One run per implementation
- Small workload
- No warm-up measurements recorded
- No CPU or memory measurements
- No per-backend distribution measurements
- No network impairment during this experiment

### Next experiments

- Repeat tests three times
- Test concurrency levels 50, 200 and 500
- Compare Round Robin, Least Connections and IP Hash
- Measure failure detection and recovery
- Test network impairment scenarios
- Generate comparative performance graphs

## Timed failure and recovery

On Linux with HAProxy, Docker, and Python 3.10+, run from the repository root:

```sh
python3 tools/benchmark/failure.py --backend docker --algo rr
```

The runner creates three temporary Nginx containers on loopback ports 19001–19003
and HAProxy on 8081. Use `--port 8080` for the alternate frontend, or
`SLB_PORT=8080 haproxy -db -f backends/haproxy/haproxy.cfg` when starting
HAProxy directly. Its default frontend remains 8081. The configs close HTTP
connections and check for HTTP 200 every second, with three failures to go
down and one successful check to return. The runner sends a keep-alive request
during preflight and verifies the close header and EOF.

Each run holds 50, 200 or 500 closed-loop client workers for 60 seconds, issuing
a new GET after each response. Backend 2 stops at 30 seconds and restarts at
45 seconds; HAProxy health transitions are sampled approximately every 100 ms.
The JSON records actual action and observation times relative to load start.
Failure detection and recovery delays include polling uncertainty and the time
to execute the stop/start command. CPU usage is HAProxy process time as a
percentage of one logical CPU. Outstanding requests include connection setup;
sampled HAProxy frontend sessions measure accepted concurrency independently.
IP hash uses a single loopback client IP, so requests can remain on a single
backend even while the health checker observes backend 2 going down.

Open the generated `dashboard.html` beside the CSV and JSON in
`results/benchmarks/failure/<run>/`. Counts are by completion time; requests
outstanding at the 60-second cutoff are cancelled and excluded. Each phase's
throughput is successful completions divided by its actual wall time; p50,
p95 and p99 cover successful requests. Health polls use the HAProxy stats
socket and do not count as workload requests. The dashboard generator
checks CSV/JSON agreement, phase totals and latency ordering.

`--backend local` uses the project's asyncio development backends with the same
delays. Docker and local results are labeled separately. CI runs Docker interface checks, a routed smoke trial, a 500-client loopback diagnosis, and a selected-victim source-hash trial. The full routed matrix is opt-in.

The submitted Docker measurements cover all nine algorithm/concurrency combinations. [Results and dashboards](failure/submitted-46240895411/README.md)

## Current runner and evidence

The maintained runner defaults to port 8081. Its JSON records actual measurement duration and command completion timestamps. The 60-second schedule, stop at 30 seconds and restart at 45 seconds are targets. New per-run names include concurrency and repetition. Use the short smoke test before requesting the routed matrix. [Runner commands and inventory](../../tools/benchmark/README.md) · [Measurement definitions](../../docs/benchmark/methodology.md)

The automated, experiments, reports and failure/local-94893500 directories preserve earlier checkout data. Their schemas and environments differ from the routed suite. The submitted-46240895411 directory remains the original published loopback dataset.

[500-client diagnosis and selected-source failover](failure/diagnostics-46245890727/README.md)

[Complete routed matrix, aggregate plot, CSVs and nine dashboards](failure/routed-46245670337/README.md)
