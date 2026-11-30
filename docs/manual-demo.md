# Software load balancer with health checks · CS3001 evaluation

**Evaluation question:** Can a client keep using the same frontend when a backend fails, and what does the network carry while the proxy makes that decision?

| Presenter and contribution | What to show the instructor | GitHub record |
|---|---|---|
| **Abbas Ahmed · Network** | Use the [diagram](../network/topology.md) to trace the two TCP connections. Show the router transit interface, explain where backend traffic is shaped, and inspect the packet capture. | [Network PR #2](https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/pull/2) and the [network directory history](https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/commits/main/network) |
| **Aazan Noor Khuwaja · Backends and benchmarking** | Open the [Docker backend application](../backends/nginx/app.py). Show how each service identifies itself and how `DELAY_MS` affects application requests while health probes stay fast. Explain the HAProxy reference config and the measured comparison below. Explain the backend2 stop and restart. | [Docker backend PR #5](https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/pull/5) and [HAProxy and benchmark PR #9](https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/pull/9) |
| **Mushaf Ali Mir · Python proxy** | Send six client requests and explain how the [proxy](../src/proxy.py) selects a backend. While backend2 stops and restarts, show the DOWN/UP log and which backends receive the next requests. | [Proxy PR #1](https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/pull/1), [health checks PR #4](https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/pull/4), and [dynamic weighting and keep-alive](https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/commit/06f7ac9) |

## Present all three implementations together

[Follow the nested command and request flowcharts](presentation-flow.md).

From the repository root on the evaluation laptop, run:

```bash
sudo ./tools/benchmark/routed.sh normal --check-only
sudo ./tools/benchmark/routed.sh normal --presentation --visual
```

Open the printed loopback address to see the stages, actual backend replies, DOWN/UP transitions, and cleanup. Omit `--visual` for terminal output only.

Use Linux with Docker running, PyYAML available to root's Python, curl, and the networking tools in the [network guide](../network/README.md). Allow time for Docker to build the image on the first run.

1. **Abbas** traces the path during topology verification. The launcher creates a private copy of the seven-node lab. In this configuration the backend namespaces forward packets to Docker services at 10.10.4.2, .6, and .10 on port 80.
2. **Aazan** identifies the three Docker services. Their configured application delays are 0, 100 and 500 ms. The launcher checks their health from the LB, then stops and restarts only the second application container during the exercise.
3. **Mushaf** explains the six replies in each phase. Expect two from each backend initially, three each from backend1 and backend3 after DOWN, and two from each after UP. The launcher checks these counts and prints the proxy's health transitions. Its processes and containers are temporary.
4. Show the packet example and comparison table below. The capture comes from the lightweight routed exercise; the throughput table comes from separate steady-state measurements. The live exercise measures functional recovery.

## Lightweight manual rehearsal

For a manual rehearsal without Docker, the following steps use Mushaf's development backend directly inside Abbas's backend namespaces. Each terminal exposes one part of the request path.


Run from the repository root on Linux. The proxy needs Python with PyYAML.
For a fresh lab follow the [network setup instructions](../network/README.md).
For an existing lab, start with `sudo ./network/verify.sh`. All 34 checks should pass.

## Start the services

Use a separate terminal for each line so you can stop one backend with Ctrl+C and watch the others keep working.
If an older backend is still running, stop it in its terminal before restarting it.
Each service listens on its own namespace address so the LB can reach it.

```bash
sudo ip netns exec backend1 env BIND_HOST=10.10.3.11 PORT=9001 NAME=backend1 python3 -u tools/dev_backend.py
sudo ip netns exec backend2 env BIND_HOST=10.10.3.12 PORT=9002 NAME=backend2 python3 -u tools/dev_backend.py
sudo ip netns exec backend3 env BIND_HOST=10.10.3.13 PORT=9003 NAME=backend3 python3 -u tools/dev_backend.py
```

## Check each hop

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

## Show the packets and measurements

Open [the 40-packet trace](packet-traces/routed-http.pcapng) in Wireshark. It was recorded on r1's transit interface during a private run of this topology, filtered to backend1 on TCP port 9001. Use **Analyze → Decode As → HTTP** for TCP port 9001 if needed. Filter on `http.request` and inspect the request URI. A request to `/` carries application traffic; the periodic request to `/health` checks whether the backend can serve traffic. Follow the application TCP stream to see the backend name in its reply. The upstream source IP is the LB, 10.10.1.20.

For the current measurements, open the [three figures and compact results table](benchmark/evidence/README.md). The coverage line gives the number of completed conditions.

For the throughput and latency figures, compare the two implementations at the same algorithm and client count. The bars show means across three repetitions; the error bars show run-to-run spread. Read the error percentage alongside throughput. On the failure timeline, point to the interval from stop to DOWN and the interval from restart to UP. The routed Docker demonstration and these timed private-loopback trials use different network paths.

If asked about the other algorithms, least connections chooses the healthy backend with the fewest active requests and uses total requests to break ties. IP hash starts from a hash of the client's source IP, so one client can keep reaching the same backend. Sequential requests from one client can illustrate affinity; competing in-flight requests are needed to illustrate least connections.

## Diagnose and clean up

If ping works but a direct request fails, inspect the listener with `sudo ip netns exec backend1 ss -ltn`. Expect 10.10.3.11:9001. A loopback address means the backend is listening only inside its own namespace.

On the demo host, Docker's host firewall blocked forwarding on both lab bridges. Two temporary host rules allowed traffic within br-client and br-backend. Keep them for the session. If you added those rules, remove each once after stopping the services with Ctrl+C:

```bash
sudo iptables -D FORWARD -i br-client -o br-client -j ACCEPT
sudo iptables -D FORWARD -i br-backend -o br-backend -j ACCEPT
```

When finished with the lab, run `sudo ./network/teardown.sh`.

### Follow one request in the live viewer

Select **Request 4** to see the client send GET /, the proxy choose an upstream, the backend app receive and write its reply, the Nginx access record and the client receive the backend name. Steps appear as each process reports them. Docker log delivery can lag the client reply. Replay shows the recorded observations at reading speed. The router labels show the configured route. Open the packet traces to inspect individual packets.

Expand **Health probes** to see startup checks, periodic probe outcomes and health transitions. Only application replies fill the three live bars. The saved throughput, latency and failure figures summarize earlier benchmark runs.
