<h1 align="center">Software Load Balancer with Health Checks</h1>
<p align="center"><strong>CS3001 Computer Networks</strong><br>Abbas Ahmed · Aazan Noor Khuwaja · Mushaf Ali Mir</p>
<p align="center"><a href="#instructor-presentation">Run the presentation</a> · <a href="#presenter-walkthrough">Presenter walkthrough</a> · <a href="docs/benchmark/evidence/README.md">View results</a> · <a href="docs/report/project.pdf">Read the report</a></p>

## How a request travels

A client sends HTTP requests to one frontend. The Python proxy selects a healthy backend. Stop one Docker service and the same client continues through the two survivors after the proxy detects the failure. Restore the service and it rejoins rotation.

```text
client ── first TCP connection ──► Python proxy
                                      └── second TCP connection ──► r1 ──► r2 ──► selected Docker backend
```

| Member | What they built | Where to look |
|---|---|---|
| Abbas Ahmed | The two-router network that carries traffic between the proxy and backends | [Topology and addresses](network/topology.md) |
| Mushaf Ali Mir | The Python proxy that selects a backend and checks its health | [Proxy implementation](src/proxy.py) |
| Aazan Noor Khuwaja | The Docker backend services, HAProxy reference and benchmark tooling | [Backend services](backends/nginx/) · [Benchmark guide](tools/benchmark/README.md) |

[Command flowchart](docs/presentation-flow.md) · [Shared interface contract](docs/interfaces.md)

## Instructor presentation

### 1. Prepare the Linux host

Use a Linux host with a working Docker daemon and permission to create network namespaces. On Ubuntu, the following packages supply the other presentation and benchmarking tools. Docker must be installed and running separately. The viewer uses Python's standard library and your browser.

```bash
sudo apt install python3 python3-yaml iproute2 iputils-ping util-linux procps gawk curl haproxy tcpdump
```

### 2. Check the environment and launch

Run these commands from the repository root. The first checks prerequisites. The second starts the isolated topology, services and local viewer.

```bash
sudo ./tools/benchmark/routed.sh normal --check-only
sudo ./tools/benchmark/routed.sh normal --presentation --visual
```

Open the printed loopback URL. The first run builds the backend image and may need internet access to obtain its base image and Nginx. Later stages create an isolated copy of the network. Select a request to follow the client, proxy, Nginx and backend app. Replay its recorded steps, expand health probes or watch the reply counts change. The benchmark figures show saved experiments. Closing the browser leaves the terminal run going. Omit `--visual` for the terminal-only presentation.

### 3. Verify failover and recovery

| What you see | Why it matters |
|---|---|
| Environment and network checks pass | The client and LB can reach the backend network across the two routers. |
| Healthy batch: 2 / 2 / 2 | Six requests share all three Docker services. |
| Stop backend2, then DOWN: 3 / 0 / 3 | The network holder stays alive. Three failed health probes remove the application from rotation. |
| Restart backend2, then UP: 2 / 2 / 2 | One successful probe restores it to rotation. |
| Cleanup and final result | The launcher removes its own temporary services, holders and image. With the visual view, press Enter when finished reviewing the result. |

[Presenter roles and walkthrough](#presenter-walkthrough) · [Client capture](docs/packet-traces/client-http.pcapng) · [Upstream capture](docs/packet-traces/routed-http.pcapng)

## Run manually on localhost

Run from the repository root. With no Docker, the development backends provide the same HTTP interface:

```bash
# Each backend should run in its own terminal.
PORT=9001 NAME=backend1 DELAY_MS=0   python3 tools/dev_backend.py
PORT=9002 NAME=backend2 DELAY_MS=100 python3 tools/dev_backend.py
PORT=9003 NAME=backend3 DELAY_MS=500 python3 tools/dev_backend.py

# Start custom proxy in a fourth terminal (requires PyYAML).
python3 src/proxy.py --algo roundrobin   # or leastconn, iphash
# Send the client request from another terminal while the proxy runs.
curl -i http://127.0.0.1:8080/
```

Or, after starting the same backends, test HAProxy using a separate port:

```bash
haproxy -c -f backends/haproxy/haproxy.cfg
haproxy -db -f backends/haproxy/haproxy.cfg   # defaults to :8081
# Use another terminal while HAProxy runs in the foreground.
curl -i http://127.0.0.1:8081/health
```

The backend containers can be started by the disposable `failure.py` runner; it manages its *own* temporary backend ports `19001`–`19003` and removes only its owned resources on exit. Do not run failure tests while teammates are using those same lab resources.

## Verification and benchmarks

```bash
# Offline: syntax checks and all Python unit tests; does not modify running services.
bash scripts/check_local.sh --offline

# Live: additionally requires HAProxy and all three backends already on :9001–:9003.
bash scripts/check_local.sh --live
```

### Compare algorithms and exercise failover

```bash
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

## Presenter walkthrough

<details>
<summary>Open the team speaking notes, manual rehearsal commands and cleanup steps</summary>

**Evaluation question:** Can a client keep using the same frontend when a backend fails, and what does the network carry while the proxy makes that decision?

| Presenter and contribution | What to show the instructor | GitHub record |
|---|---|---|
| **Abbas Ahmed · Network** | Use the [diagram](network/topology.md) to trace the two TCP connections. Show the router transit interface, explain where backend traffic is shaped, and inspect the packet capture. | [Network PR #2](docs/https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/pull/2) and the [network directory history](docs/https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/commits/main/network) |
| **Aazan Noor Khuwaja · Backends and benchmarking** | Open the [Docker backend application](backends/nginx/app.py). Show how each service identifies itself and how `DELAY_MS` affects application requests while health probes stay fast. Explain the HAProxy reference config and the measured comparison below. Explain the backend2 stop and restart. | [Docker backend PR #5](docs/https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/pull/5) and [HAProxy and benchmark PR #9](docs/https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/pull/9) |
| **Mushaf Ali Mir · Python proxy** | Send six client requests and explain how the [proxy](src/proxy.py) selects a backend. While backend2 stops and restarts, show the DOWN/UP log and which backends receive the next requests. | [Proxy PR #1](docs/https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/pull/1), [health checks PR #4](docs/https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/pull/4), and [dynamic weighting and keep-alive](docs/https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/commit/06f7ac9) |

### Present all three implementations together

[Follow the nested command and request flowcharts](docs/presentation-flow.md).

From the repository root on the evaluation laptop, run:

```bash
sudo ./tools/benchmark/routed.sh normal --check-only
sudo ./tools/benchmark/routed.sh normal --presentation --visual
```

Open the printed loopback address to see the stages, actual backend replies, DOWN/UP transitions, and cleanup. Omit `--visual` for terminal output only.

Use Linux with Docker running, PyYAML available to root's Python, curl, and the networking tools in the [network guide](network/README.md). Allow time for Docker to build the image on the first run.

1. **Abbas** traces the path during topology verification. The launcher creates a private copy of the seven-node lab. In this configuration the backend namespaces forward packets to Docker services at 10.10.4.2, .6, and .10 on port 80.
2. **Aazan** identifies the three Docker services. Their configured application delays are 0, 100 and 500 ms. The launcher checks their health from the LB, then stops and restarts only the second application container during the exercise.
3. **Mushaf** explains the six replies in each phase. Expect two from each backend initially, three each from backend1 and backend3 after DOWN, and two from each after UP. The launcher checks these counts and prints the proxy's health transitions. Its processes and containers are temporary.
4. Show the packet example and comparison table below. The capture comes from the lightweight routed exercise; the throughput table comes from separate steady-state measurements. The live exercise measures functional recovery.

### Lightweight manual rehearsal

For a manual rehearsal without Docker, the following steps use Mushaf's development backend directly inside Abbas's backend namespaces. Each terminal exposes one part of the request path.


Run from the repository root on Linux. The proxy needs Python with PyYAML.
For a fresh lab follow the [network setup instructions](network/README.md).
For an existing lab, start with `sudo ./network/verify.sh`. All 34 checks should pass.

### Start the services

Use a separate terminal for each line so you can stop one backend with Ctrl+C and watch the others keep working.
If an older backend is still running, stop it in its terminal before restarting it.
Each service listens on its own namespace address so the LB can reach it.

```bash
sudo ip netns exec backend1 env BIND_HOST=10.10.3.11 PORT=9001 NAME=backend1 python3 -u tools/dev_backend.py
sudo ip netns exec backend2 env BIND_HOST=10.10.3.12 PORT=9002 NAME=backend2 python3 -u tools/dev_backend.py
sudo ip netns exec backend3 env BIND_HOST=10.10.3.13 PORT=9003 NAME=backend3 python3 -u tools/dev_backend.py
```

### Check each hop

From another terminal, ask each backend for its name from the LB. This checks routing and the HTTP listeners together.

```bash
for endpoint in 10.10.3.11:9001 10.10.3.12:9002 10.10.3.13:9003; do
  sudo ip netns exec lb curl --noproxy '*' -fsS --max-time 3 "http://$endpoint/"
done
```

Start the proxy in the LB namespace. The manual config gives it the same addresses you just checked.

```bash
sudo ip netns exec lb "$(command -v python3)" -u src/proxy.py --algo roundrobin --config network/manual.yaml
```

In a separate terminal send six requests from the client. Each backend should answer twice.

```bash
for i in 1 2 3 4 5 6; do
  sudo ip netns exec client curl --noproxy '*' -fsS --max-time 3 http://10.10.1.20:8080/
done
```

Stop backend2 with Ctrl+C. Wait for DOWN in the proxy terminal, then repeat the six requests. Only backend1 and backend3 should answer. Restart backend2 using its original command, wait for UP, then repeat. All three should answer again.

### Show the packets and measurements

Open [the 40-packet trace](docs/packet-traces/routed-http.pcapng) in Wireshark. It was recorded on r1's transit interface during a private run of this topology, filtered to backend1 on TCP port 9001. Use **Analyze → Decode As → HTTP** for TCP port 9001 if needed. Filter on `http.request` and inspect the request URI. A request to `/` carries application traffic; the periodic request to `/health` checks whether the backend can serve traffic. Follow the application TCP stream to see the backend name in its reply. The upstream source IP is the LB, 10.10.1.20.

For the current measurements, open the [three figures and compact results table](docs/benchmark/evidence/README.md). The coverage line gives the number of completed conditions.

For the throughput and latency figures, compare the two implementations at the same algorithm and client count. The bars show means across three repetitions; the error bars show run-to-run spread. Read the error percentage alongside throughput. On the failure timeline, point to the interval from stop to DOWN and the interval from restart to UP. The routed Docker demonstration and these timed private-loopback trials use different network paths.

If asked about the other algorithms, least connections chooses the healthy backend with the fewest active requests and uses total requests to break ties. IP hash starts from a hash of the client's source IP, so one client can keep reaching the same backend. Sequential requests from one client can illustrate affinity; competing in-flight requests are needed to illustrate least connections.

### Diagnose and clean up

If ping works but a direct request fails, inspect the listener with `sudo ip netns exec backend1 ss -ltn`. Expect 10.10.3.11:9001. A loopback address means the backend is listening only inside its own namespace.

On the demo host, Docker's host firewall blocked forwarding on both lab bridges. Two temporary host rules allowed traffic within br-client and br-backend. Keep them for the session. If you added those rules, remove each once after stopping the services with Ctrl+C:

```bash
sudo iptables -D FORWARD -i br-client -o br-client -j ACCEPT
sudo iptables -D FORWARD -i br-backend -o br-backend -j ACCEPT
```

When finished with the lab, run `sudo ./network/teardown.sh`.

#### Follow one request in the live viewer

Select **Request 4** to see the client send GET /, the proxy choose an upstream, the backend app receive and write its reply, the Nginx access record and the client receive the backend name. Steps appear as each process reports them. Docker log delivery can lag the client reply. Replay shows the recorded observations at reading speed. The router labels show the configured route. Open the packet traces to inspect individual packets.

Expand **Health probes** to see startup checks, periodic probe outcomes and health transitions. Only application replies fill the three live bars. The saved throughput, latency and failure figures summarize earlier benchmark runs.

</details>
