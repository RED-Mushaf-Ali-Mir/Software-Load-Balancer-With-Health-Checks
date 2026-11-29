# Benchmark tooling

Run commands from the repository root. This folder intentionally contains **two different experiment families**; do not pool their measurements.

| File | Role |
|---|---|
| `experiment.py` | Alternating paired Python LB vs HAProxy **steady-state baseline** on ports 8080/8081; no backend failure |
| `plot_compare.py` | Canonical baseline CSV and four PNG figures from matched sessions; Matplotlib required |
| `experiment_report.py` | Console statistics for baseline sessions (no plotting dependency) |
| `graphs_v2.py` | Optional offline HTML baseline dashboard; different output from PNG plots |
| `failure.py` | HAProxy-only controlled stop/restart, health transitions, client failures and optional `--trace-errors` |
| `failure_report.py` | Failure JSON/CSV validation, phase dashboards, mean/sample SD and routed matrix plot |
| `verify_backends.py` | Read-only backend interface/latency/connection-close check on published ports |
| `routed.sh` | Root-only disposable topology launcher using the team's `network/` scripts |
| `tests/` | Unit/regression tests for failure and baseline report invariants |

## Local checks

```bash
bash scripts/check_local.sh --offline
bash scripts/check_local.sh --live       # HAProxy and backends required
python3 -m unittest discover -s tools/benchmark/tests -v
```

## Python vs HAProxy baseline

Start the three backends on `127.0.0.1:9001`–`:9003` with `DELAY_MS=0/100/500`. Keep ports 8080 and 8081 free. Run as your regular user:

```bash
bash scripts/run_comparison.sh smoke      # RR, 50 clients, 10s, one pair
bash scripts/run_comparison.sh rr         # 50/200/500, 60s, 3 pairs
bash scripts/run_comparison.sh leastconn
bash scripts/run_comparison.sh iphash
# Never rerun a full suite merely to regenerate reports.
python3 tools/benchmark/plot_compare.py --duration 60 --repeats 3 --allow-partial
python3 tools/benchmark/plot_compare.py --duration 10 --repeats 1 --allow-partial \
  --output results/benchmarks/reports/smoke
```

The collector accepts only matched implementations from the same session, prefers **more paired repetitions** before recency, and reports incomplete algorithm/load combinations. **A `--allow-partial` chart is not evidence that the full matrix exists**. The baseline measures successful throughput, successful-request latency percentiles, backend selection and failed responses; it does not measure outages, CPU, network profiles or an entire client-IP population. A single-IP hash may consistently select the slowest backend.

## HAProxy failure/recovery

```bash
sudo python3 tools/benchmark/failure.py --backend docker --smoke --algo rr --concurrency 50 --trace-errors
sudo python3 tools/benchmark/failure.py --backend docker --smoke --algo leastconn --concurrency 50
sudo python3 tools/benchmark/failure.py --backend docker --smoke --algo iphash \
  --victim selected --concurrency 50
# Full 60-second trial: remove --smoke, set --repeats 3 for repeated measurements.
sudo python3 tools/benchmark/failure.py --backend docker --algo rr --concurrency 50 --repeats 3
```

The 14-second smoke trial requests backend stop at 3 seconds and restart at 9 seconds; the full trial requests stop at 30 seconds and restart at 45 seconds. Actual command/observation times are saved independently. The script starts its own Docker containers, not the existing published-port backends, and cleans them up on completion. `sudo` results may be root-owned. `--trace-errors` saves **aggregated** server, termination, retry and accepted/completed phase information in JSON; raw error logs are temporary.

Routed profile example (root, Docker and netns prerequisites):

```bash
sudo tools/benchmark/routed.sh delay --algo rr --repeats 3
```

This uses teammates' topology scripts, not the existing lab. The HAProxy-only routed experiments were recorded under `results/benchmarks/failure/routed-46245670337/`. Validate a single run directory without rewriting outputs:

```bash
python3 tools/benchmark/failure_report.py results/benchmarks/failure/docker-EXAMPLE --check
```

For plots and full-methodology caveats, consult [measurement methodology](../../docs/benchmark/methodology.md), [recorded findings](../../docs/benchmark/local-findings.md), and [results index](../../results/benchmarks/README.md).
