# Aazan's benchmark tools

Run commands from the repository root on Linux. The timed suite requires Python 3.10+, HAProxy and Docker. The routed launcher also requires root, iproute2 (including tc), nsenter, and unshare.

```bash
python3 -m unittest discover -s tools/benchmark/tests -v
python3 tools/benchmark/verify_backends.py
python3 tools/benchmark/failure.py --backend local --smoke --algo iphash --victim selected --concurrency 50
python3 tools/benchmark/failure.py --backend docker --algo rr --concurrency 500 --repeats 3
sudo tools/benchmark/routed.sh delay --algo rr --repeats 3
```

The 14-second smoke run stops at 3 seconds and restarts at 9. Omit `--smoke` for 60 seconds, stop at 30, restart at 45. The default victim is backend2. Use `--algo iphash --victim selected` to verify the source IP's actual backend before stopping it. All commands operate on runner-created services except the read-only published-port verifier. HAProxy defaults to 8081; `--port 8080` runs a compatible isolated reference. Run the final matrix by varying `normal|delay|bandwidth` and `rr|leastconn|iphash`. Each invocation defaults to all three concurrencies.

| File | Status and callers |
|---|---|
| failure.py | Active timed runner. Called by routed.sh, CI and CLI. |
| routed.sh | Active private-topology launcher. Calls teammates' setup, routing, verification and netem scripts. |
| verify_backends.py | Active read-only Docker interface checks on ports 9001–9003. Used by CI. |
| failure_report.py | Active failure CSV/JSON validator, dashboard and repeated-trial statistics. Called by failure.py; use `python3 tools/benchmark/failure_report.py --check RUN_DIR` for read-only validation. |
| tests/test_failure.py | Active regression checks for metrics, ordering, cleanup and identity. |
| experiment.py | Active alternating Python vs HAProxy baseline. Source of shared algorithm names and percentile function. |
| experiment_report.py, graphs_v2.py | Active text and HTML views of baseline experiments; distinct input schema from failure.py. |
| archive/experiment_failure.py.txt | Preserved local prototype, byte-for-byte. It addressed named existing containers; the maintained runner creates its own. |

The submitted loopback measurements, local development history and new routed measurements have separate directories. Superseded tutorial scripts and regenerable old HTML previews were removed from the active tree; historical datasets remain in Git. [Results](../../results/benchmarks/README.md) · [Methodology](../../docs/benchmark/methodology.md)

To rebuild the combined plot and means/SD from a downloaded, complete routed result tree, use `python3 tools/benchmark/failure_report.py --matrix PATH` in a Python environment with Matplotlib. The standard runner, validator, per-run HTML and unit tests use the standard library.

The older ApacheBench wrapper scripts were retired after the timed `experiment.py` and `failure.py` workflows replaced them. Historical ApacheBench text and CSV results remain in `results/benchmarks/` for reference.
