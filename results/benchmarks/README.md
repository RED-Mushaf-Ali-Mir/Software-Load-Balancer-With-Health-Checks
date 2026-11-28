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
