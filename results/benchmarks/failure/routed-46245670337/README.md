# Routed Docker failure matrix

HAProxy ran on the lab's lb node and a closed-loop client ran on the client node. Each of the 27 algorithm/profile/concurrency combinations has three 60-second trials, for 81 trials total. The matrix used the fixed backend2 victim, regardless of source-hash selection. The normal profile applied no impairment. Delay added 100 ms and bandwidth capped egress at 10 Mbit/s on backend1. Each job shared one machine across repetitions. [Measurement workflow](https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/actions/runs/46245670337)

![HAProxy throughput and p95 latency by concurrency and network profile, with sample SD](performance.png)

**At 500 clients.** Throughput counts successful responses only. Error bars and ± values are the sample standard deviation over three measurements.

| Profile | Algorithm and dashboard | Successful requests/s | p95 latency, ms | Mean failed requests/run |
|---|---|---:|---:|---:|
| normal | [rr](normal/rr/dashboard.html) | 2,066.6 ± 2.1 | 502.0 ± 0.0 | 691.7 |
| normal | [leastconn](normal/leastconn/dashboard.html) | 2,885.1 ± 16.7 | 506.7 ± 0.8 | 692.7 |
| normal | [iphash](normal/iphash/dashboard.html) | 1,893.3 ± 52.3 | 106.9 ± 1.6 | 2,102.3 |
| delay | [rr](delay/rr/dashboard.html) | 1,526.6 ± 20.4 | 502.0 ± 0.1 | 679.3 |
| delay | [leastconn](delay/leastconn/dashboard.html) | 1,539.6 ± 21.7 | 518.0 ± 1.1 | 454.3 |
| delay | [iphash](delay/iphash/dashboard.html) | 1,563.1 ± 64.2 | 202.8 ± 0.5 | 2,084.3 |
| bandwidth | [rr](bandwidth/rr/dashboard.html) | 2,028.2 ± 27.8 | 505.1 ± 0.1 | 687.0 |
| bandwidth | [leastconn](bandwidth/leastconn/dashboard.html) | 2,909.9 ± 8.7 | 506.6 ± 0.2 | 676.7 |
| bandwidth | [iphash](bandwidth/iphash/dashboard.html) | 1,930.3 ± 29.4 | 413.0 ± 531.1 | 2,002.0 |

All 81 runs observed DOWN and UP, verified all three services after recovery, and sampled the requested number of outstanding clients after warm-up. No successful request both started and completed on backend2 wholly inside its observed DOWN interval. Per-run JSON also contains independent frontend sessions, every observed health transition, and errors associated with the latest observed state.

[All 162 phase summaries, means and sample SD](statistics.csv) · [Measurement definitions](../../../../docs/benchmark/methodology.md) · [Separate selected-victim and diagnostic trials](../diagnostics-46245890727/README.md)
