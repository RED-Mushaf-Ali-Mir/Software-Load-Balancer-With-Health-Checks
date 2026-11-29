# Docker failure benchmark results

Each configuration ran once for 60 seconds on a GitHub-hosted Linux runner. Each algorithm used three isolated Nginx containers with application delays of 0, 100, and 500 ms. The runner issued a kill for backend 2 at 30 seconds and a restart at 45 seconds. Detection and recovery measure the interval from each command to the observed HAProxy state change. [Workflow run](https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/actions/runs/46240895411)

| Algorithm | Clients | Successful req/s | p95 ms | Failed | Detection s | Recovery s | Median frontend sessions |
|---|---:|---:|---:|---:|---:|---:|---:|
| rr | 50 | 223.8 | 502.1 | 63 | 2.22 | 1.31 | 50 |
| rr | 200 | 885.0 | 501.9 | 262 | 2.12 | 1.21 | 200 |
| rr | 500 | 1777.0 | 518.1 | 629 | 2.44 | 1.42 | 498 |
| leastconn | 50 | 1871.7 | 102.6 | 239 | 2.62 | 0.61 | 49 |
| leastconn | 200 | 2079.2 | 504.8 | 324 | 2.82 | 0.81 | 199 |
| leastconn | 500 | 2217.6 | 1026.0 | 804 | 3.15 | 1.01 | 498 |
| iphash | 50 | 97.3 | 503.4 | 0 | 2.12 | 1.21 | 50 |
| iphash | 200 | 339.1 | 503.0 | 140 | 2.12 | 1.01 | 200 |
| iphash | 500 | 805.5 | 504.0 | 409 | 3.02 | 0.91 | 500 |

The minimum sampled number of outstanding requests after the first second equaled the target in all nine runs. Frontend sessions are HAProxy's independent count of accepted sessions. Connection establishment and response turnover can make this lower than outstanding requests. The sample interval was approximately 100 ms. Source hash used one client IP. Per-backend counts show which server actually received traffic.

The phase CSV includes successful req/s, p50/p95/p99 latency, backend counts, error counts, run-level HAProxy CPU and transition times. The `all` row summarizes the complete run. The five time-window rows partition the same requests. [Combined phase CSV](phases.csv)

Open a downloaded dashboard in a browser to inspect its phase tables and linked source files. [Round robin](rr/dashboard.html) · [Least connections](leastconn/dashboard.html) · [Source hash](iphash/dashboard.html)

At 500 clients, round robin recorded 49 failures before the stop, 573 between the stop and restart commands, and seven after HAProxy reported recovery. Least connections recorded 325 failures before the stop, and source hash recorded all 409 failures before the stop. Counting every failed request in a run as an outage failure would overstate the impact of stopping backend 2.
