# Software Load Balancer with Health Checks

Computer Networks (CS3001) team project · **Mushaf Ali Mir, Aazan Noor Khuwaja, Abbas Ahmed**

A custom Python asyncio HTTP load balancer with active health checks, tested against HAProxy using three backends with configurable request latency. The project also contains a routed Linux test topology and reproducible performance/failure measurements.

**Status:** implementation and HAProxy reference tests have been exercised; **final cross-implementation routed/failure validation, team integration and PR review are still pending**. See [benchmark methodology](docs/benchmark/methodology.md). A completed test is not evidence of an untested configuration.

## Architecture

```text
Client traffic
    ├── :8080  Python asyncio proxy (src/proxy.py)
    └── :8081  HAProxy reference (backends/haproxy/*.cfg)
                          │
               ┌──────────┼──────────┐
               ▼          ▼          ▼
        backend1:9001 backend2:9002 backend3:9003
           0 ms        100 ms      500 ms
                GET / → Hello from backendN
                GET /health → 200 OK (no artificial delay)
```

Both balancers offer **round robin**, **least connections**, and **client-IP/source hash**. Health checks run approximately once per second and mark a server DOWN after three failed checks; one successful check restores it. The lab closes connections rather than using keep-alive. The unequal delays are intentional; IP-hash from one local source can concentrate requests on one backend.

## Repository map

| Directory | Responsibility |
|---|---|
| `src/` | Mushaf's Python load balancer and supporting code |
| `network/` | Abbas's topology, namespace setup, routing and netem scripts |
| `backends/nginx/` | Three Dockerized Nginx + Python test services, driven by environment variables |
| `backends/haproxy/` | HAProxy configurations for the three algorithms |
| `tools/benchmark/` | Paired baseline runner, failure runner, checks, statistics, plots and tests |
| `scripts/` | Local offline/live checks and orchestration for baseline comparisons |
| `docs/interfaces.md` | Shared integration contract (coordinate changes with the team) |
| `docs/benchmark/` | Measurement methods, latest findings and integration handoff |
| `results/benchmarks/` | Historical/published datasets and locally generated measurements |

## Requirements

Ubuntu/Linux, Python 3.10+, HAProxy, and Docker for container-based experiments. The Python LB additionally requires **PyYAML** (`sudo apt install python3-yaml` on Ubuntu). Some routed tests require `iproute2`, `unshare`/`nsenter`, `tc` and root permissions. PNG baseline plots require Matplotlib (`sudo apt install python3-matplotlib`). The unit tests and read-only dataset validation use the standard library. Do not run two load balancers on the same port.

## Quick start (local)

Run from the repository root. With no Docker, the development backends provide the same HTTP interface:

```bash
# Each backend should run in its own terminal.
PORT=9001 NAME=backend1 DELAY_MS=0   python3 tools/dev_backend.py
PORT=9002 NAME=backend2 DELAY_MS=100 python3 tools/dev_backend.py
PORT=9003 NAME=backend3 DELAY_MS=500 python3 tools/dev_backend.py

# Start custom proxy in a fourth terminal (requires PyYAML).
python3 src/proxy.py --algo roundrobin   # or leastconn, iphash
curl -i http://127.0.0.1:8080/
```

Or, after starting the same backends, test HAProxy using a separate port:

```bash
haproxy -c -f backends/haproxy/haproxy.cfg
haproxy -db -f backends/haproxy/haproxy.cfg   # defaults to :8081
curl -i http://127.0.0.1:8081/health
```

The backend containers can be started by the disposable `failure.py` runner; it manages its *own* temporary backend ports `19001`–`19003` and removes only its owned resources on exit. Do not run failure tests while teammates are using those same lab resources.

## Verification and benchmarks

```bash
# Offline: syntax checks and all Python unit tests; does not modify running services.
bash scripts/check_local.sh --offline

# Live: additionally requires HAProxy and all three backends already on :9001–:9003.
bash scripts/check_local.sh --live

# Baseline only: two balancers, no induced backend failure.
bash scripts/run_comparison.sh smoke
# Full per-algorithm baseline (50/200/500, 60s, three pairs):
bash scripts/run_comparison.sh rr
bash scripts/run_comparison.sh leastconn
bash scripts/run_comparison.sh iphash

# Short Docker failover check; temporarily kills/restarts its own backend2.
sudo python3 tools/benchmark/failure.py --backend docker --smoke --algo rr --concurrency 50 --trace-errors
```

Baseline figures can be regenerated without rerunning measurements:

```bash
python3 tools/benchmark/plot_compare.py --duration 60 --repeats 3
# Add --allow-partial ONLY when intentionally publishing preliminary coverage.
```

For a meaningful source-hash failure test, use `--algo iphash --victim selected` so the failed backend is the one actually selected by the source client. Detailed commands and requirements: [benchmark tools](tools/benchmark/README.md) and [methodology](docs/benchmark/methodology.md).

## Evidence and limitations

- An existing **81-trial routed HAProxy-only** matrix covers three network profiles × three algorithms × three loads × three repetitions. It **does not** measure the custom Python proxy under those routed conditions.
- Local measurements include a **three-repeat, 60-second Round Robin baseline** at 50, 200 and 500 clients, plus **single 10-second tests** at 50 clients for Least Connections and IP Hash. These are not a complete three-algorithm baseline matrix.
- High-concurrency tests recorded timeouts. The comparative report shows them; it should not be used to claim a universal performance winner.
- A Docker failover diagnostic associates 502/503 errors with backend2 during the health-check detection window, with recovery verified. **Zero outage-time failures is not claimed.**

See [local findings](docs/benchmark/local-findings.md), [results index](results/benchmarks/README.md), [team interfaces](docs/interfaces.md).

## Team ownership

`src/`, `network/`, and the shared interface contract remain teammate-owned. Coordinate any changes before integration. Preserved older datasets may use different methodologies. Report actual observations and environment limits; the final report should follow the course's disclosure requirements.
