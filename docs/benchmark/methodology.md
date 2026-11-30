# HAProxy reference measurement

Each worker issues one GET at a time. The client requests connection closure and reads to EOF. The accepted response is HTTP 200 with the complete expected backend identity. Throughput is successful completions divided by the measured interval. p50, p95 and p99 interpolate between ordered successful latencies. The coordinator measures elapsed monotonic time until it cancels outstanding work at the first poll after the target duration. Warm-up ends before measurement. The sampling minimum counts client requests in progress and includes TCP connection setup. Frontend session counts come independently from HAProxy. CPU is the load balancer's user and system process time divided by elapsed time, expressed as a percentage of one logical CPU.

Stop and restart schedules, command issuance, successful command completion and observed health changes are separate timestamps. State is sampled approximately every 100 ms; CPU pressure can widen that gap. A transition may be observed while a Docker command is still returning. The JSON stores the full observed health transitions and the longest polling gap. An error is associated with the latest observation available when its request completed. This association cannot identify the server selected by every failed request.

The five disjoint phases span start to stop command, stop command to observed DOWN, DOWN to restart command, restart command to observed UP, and UP to measurement end. A response finishing after DOWN may have started earlier. The runner separately counts requests both started and completed wholly within the DOWN interval and verifies that successes reach surviving backends. Baseline errors predate the induced stop. The source-hash selected-victim trial checks three preflight identities; results describe one client IP. A fixed backend2 trial can stop an idle backend.

Each routed trial uses the team's client, lb, r1, r2 and three backend namespaces. Small /30 links connect each backend namespace to its isolated Docker network holder. Killing the application container leaves that link and its qdisc intact. HAProxy runs in lb and the generator in client. Normal, 100 ms egress delay and 10 Mbit/s egress bandwidth limit use the team's netem script on backend1 only. The runner creates a private copy of the lab and does not repurpose a live team topology. CPU, kernel, Docker networking and scheduling are shared by processes within a trial. Different algorithm/profile jobs use separate hosted VMs.

Each repetition has its own stop, restart and complete health verification. Services stay warm across repetitions; repeat estimates describe variability on the same machine. statistics.csv groups by implementation, algorithm, actual victim, victim policy, backend mode, profile, target duration, concurrency and phase. SD uses n−1 and stays blank for a single observation. Latency summaries average per-run percentiles. Historical loopback results and Python-vs-HAProxy steady-state comparisons remain separate.

Use the benchmark scripts to reproduce failure and recovery locally. The [evidence inventory](inventory.md) lists each dataset, its network setup and the measurements available for comparison.

For the targeted 500-client loopback diagnosis, `--trace-errors` enables HAProxy error-only logging. It summarizes status, selected server, retries and termination state, alongside phases at connection acceptance and estimated completion. HAProxy logs use millisecond wall-clock timestamps; client phase boundaries use monotonic time. Boundary counts can differ by one sampling or logging interval. In HAProxy terminology SC indicates a server-side connection refusal or abort during setup; SH indicates the server connection ended before complete response headers. Inspect the trace and all three observed health states before attributing an error to the killed container.


## Repeating the Python outage measurement

Use the same routed launcher as the HAProxy trial and select the implementation explicitly. This example runs three 60-second repetitions at each load. Raw files go to an external directory. Use an absolute output path writable by the launcher.

```bash
sudo bash -c 'ulimit -Sn 65536 && exec tools/benchmark/routed.sh normal --implementation python --algo rr --concurrency 50 200 500 --repeats 3 --output /var/tmp/slb-outages'
```

Repeat with `delay` and `bandwidth`, then with `leastconn` and `iphash`. Use the same victim policy across implementations for a matched comparison. By default backend2 stops at 30 s and restarts at 45 s. For an additional selected-victim source-hash experiment use `--victim selected` on **both** implementations. Those data belong in a separate group.

Python's observed DOWN and UP come from its unbuffered health-transition log. HAProxy's come from the stats socket. Both use the same polling loop, command timestamps, success-body checks, phase boundaries and process CPU measurement. HAProxy frontend session counts are available only from its stats socket. In every run, the validator checks that new successful requests during the DOWN window reached surviving backends.

For an unprivileged loopback measurement with real application stops, run `python3 tools/benchmark/failure.py --backend local --implementation python --algo rr --concurrency 50 --repeats 3 --output /tmp/slb-outages`. This exercises the timing and failure counters with development services on loopback; it is a separate workload from the routed Docker trial.
