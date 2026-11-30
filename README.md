# Software load balancer with health checks

**CS3001 Computer Networks · Abbas Ahmed, Aazan Noor Khuwaja and Mushaf Ali Mir**

A client sends HTTP requests to one frontend. The Python proxy selects a healthy backend. Stop one Docker service and the same client continues through the two survivors after the proxy detects the failure. Restore the service and it rejoins rotation.

```text
client ── first TCP connection ──► Python proxy
                                      └── second TCP connection ──► r1 ──► r2 ──► selected Docker backend
```

Abbas built the routed topology. Mushaf built the proxy and active health checks. Aazan built the Docker services, HAProxy reference and benchmarks. [Addressing diagram](network/topology.md) · [Command flowchart](docs/presentation-flow.md) · [Six-page project report](docs/report/project.pdf)

## Run the instructor presentation

Use a Linux host with a working Docker daemon and permission to create network namespaces. On Ubuntu, the following packages supply the other presentation and benchmarking tools. Docker must be installed and running separately. The viewer uses Python's standard library and your browser.

```bash
sudo apt install python3 python3-yaml iproute2 iputils-ping util-linux procps gawk curl haproxy tcpdump
```

From the checkout containing this README, check the environment, then run the complete project:

```bash
sudo ./tools/benchmark/routed.sh normal --check-only
sudo ./tools/benchmark/routed.sh normal --presentation --visual
```

Open the printed loopback URL. The first run builds the backend image and may need internet access to obtain its base image and Nginx. Later stages create an isolated copy of the network. Select a request to follow the client, proxy, Nginx and backend app. Replay its recorded steps, expand health probes or watch the reply counts change. The benchmark figures show saved experiments. Closing the browser leaves the terminal run going. Omit `--visual` for the terminal-only presentation.

| What you see | Why it matters |
|---|---|
| Environment and network checks pass | The client and LB can reach the backend network across the two routers. |
| Healthy batch: 2 / 2 / 2 | Six requests share all three Docker services. |
| Stop backend2, then DOWN: 3 / 0 / 3 | The network holder stays alive. Three failed health probes remove the application from rotation. |
| Restart backend2, then UP: 2 / 2 / 2 | One successful probe restores it to rotation. |
| Cleanup and final result | The launcher removes its own temporary services, holders and image. With the visual view, press Enter when finished reviewing the result. |

[Presenter roles and walkthrough](docs/manual-demo.md) · [Client capture](docs/packet-traces/client-http.pcapng) · [Upstream capture](docs/packet-traces/routed-http.pcapng)

## Evidence and reproduction

The [compact evidence package](docs/benchmark/evidence/README.md) contains 54 steady-state measurements summarized by condition, six timed round-robin outage trials, three figures and one metrics table. These private-loopback figures refer to proxy revision `06f7ac9`. The working checkout adds HTTP framing and request-body timeout fixes. The [measurement inventory](docs/benchmark/inventory.md) records the version boundary and routed coverage.

The [routed results](docs/benchmark/evidence/routed.csv) cover 81 Python trials and nine same-host HAProxy controls. To reproduce the full Python sweep, use a dedicated output directory outside the repo on the authorized Docker host. A sweep has 81 timed minutes plus setup and verification overhead. Audit mode reads saved trials. Run mode fills missing repetitions.

```bash
python3 tools/benchmark/routed_matrix.py "$HOME/slb-results/routed-python"
sudo bash -c 'ulimit -Sn 65536 && exec python3 tools/benchmark/routed_matrix.py "$1" --run' bash "$HOME/slb-results/routed-python"
```

[Benchmark methodology](docs/benchmark/methodology.md) · [HAProxy comparison tools](tools/benchmark/README.md)

## Troubleshooting

| Symptom | First check |
|---|---|
| Unknown presentation flag | Check `pwd` and confirm this checkout contains `tools/benchmark/presentation.py`. |
| Docker access denied | Run `sudo docker info` on the presentation host. |
| Topology check failed | Read the first FAIL line. In a manual lab, inspect the indicated address, route or bridge using the [network guide](network/README.md). |
| Ping passes, HTTP fails | In the manual lab, check `sudo ip netns exec backend1 ss -ltn`. In the Docker run, check the failed container startup or health stage in the terminal. |
| Interrupted run | Read the cleanup result. Inspect any reported container ID or image by name. The launcher uses a unique image per run. |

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
| `docs/benchmark/evidence/` | Saved graphs and compact results tables for the instructor |
| `docs/packet-traces/` | Client and router packet samples for inspection in Wireshark |
| `docs/report/` | Six-page report, its source and annotated screenshots |
| `results/benchmarks/` | Historical/published datasets and locally generated measurements |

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
