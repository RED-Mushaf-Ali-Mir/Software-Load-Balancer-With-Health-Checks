# Python and HAProxy measurements

[Throughput](throughput.png) and [p95 latency](latency_p95.png) summarize the completed steady-state conditions in [the table](metrics.csv). Each plotted bar represents three paired 60-second trials on private loopback with development backends at 0, 100 and 500 ms. Error bars show one sample standard deviation across repetitions. Each worker opens a fresh connection for every GET. The proxy revision is 06f7ac9. Python per-request logging was enabled in these baseline runs.

[The failure timeline](failure-timeline.png) shows individual 60-second round-robin trials with 50 clients, also on private loopback. Real backend2 processes were stopped and restarted under continuous traffic. Each symbol is a measured event. Detection time runs from the stop command to observed DOWN. Recovery time runs from the restart command to observed UP. DOWN-window validation checks requests that started and finished while the backend was down.

Read the table by test, implementation, algorithm, load and phase. Throughput and successful-request percentiles are run means. Failure counts are summed; backend percentages are shares of successful requests. Steady-state error percentage is the mean of per-run percentages. Outage phase error percentages use pooled counts. CPU is measured for the load-balancer process over whole outage trials and expressed as a percentage of one core. Blank CPU cells mean the metric was not collected at that granularity.

These measurements use Linux 7.0.0-44-generic, Python 3.14 and HAProxy 3.2.25. They establish loopback performance and application failure behavior. The historical 81 HAProxy Docker trials belong to a separate routed dataset. The routed sweep and same-host HAProxy controls are summarized below. See the [benchmark methodology](../methodology.md) for the matching schedule and settings.

## Repeat one condition

Start the three development services from the repository README with delays of 0, 100 and 500 ms. Ensure both proxy ports (8080 and 8081) are available. This example runs Python and HAProxy in alternating order for three pairs. Change the algorithm or client count to repeat another row.

```bash
python3 tools/benchmark/experiment.py --algo leastconn --concurrency 50 --duration 60 --repeats 3 --output "$HOME/slb-results/experiments"
```

For the failure timeline, each implementation uses its own temporary services and a fixed backend2 victim:

```bash
for impl in python haproxy; do
  python3 tools/benchmark/failure.py --backend local --implementation "$impl" --algo rr --concurrency 50 --repeats 3 --output "$HOME/slb-results/outages"
done
```

## Completed measurements

9 of 9 steady-state algorithm/load conditions have three complete pairs. 3 haproxy outage trials, 3 python outage trials.

## Interpreting the results

- With 500 round-robin clients, Python averaged 1,616 successful requests/s and HAProxy 2,015. Both recorded zero errors in those three steady-state repetitions. This comparison uses the development backends and the machine described above.
- In the 50-client backend2 outage trials, Python detected failure in 2.489 s on average and recovery in 0.571 s. HAProxy took 2.370 s and 0.407 s respectively. Across three runs Python recorded 753 failed requests and HAProxy 169. The phase rows count when a request finished; a request can begin before DOWN and finish afterward.
- In separate 14-second source-hash diagnostics, three preflight requests from one client all selected backend3 in both implementations. Stopping that selected backend sent new successful requests to backend1 with Python and backend2 with HAProxy. Both resumed routing to backend3 after recovery. These checks establish affinity and fallback for that client; they are excluded from the 60-second comparisons.

## Routed Docker results on the evaluation laptop

The corrected Python proxy completed 81 real-container trials: round robin, least connections and IP hash at 50, 200 and 500 clients under normal, delay and bandwidth profiles, with three 60-second repetitions per cell. Backend2 stopped at 30 s and restarted at 45 s. Nine HAProxy controls repeated round robin at 50 clients on the same host and three profiles. All 90 runs passed the phase-count, survivor-routing and recovery checks. The older 81 HAProxy trials remain a separate historical series.

| Profile | Python req/s | HAProxy req/s | Python p95 ms | HAProxy p95 ms |
|---|---:|---:|---:|---:|
| normal | 231.6 | 222.0 | 505.3 | 504.8 |
| delay | 172.7 | 165.4 | 504.3 | 503.8 |
| bandwidth | 232.1 | 221.5 | 504.5 | 505.0 |

Values average three runs across the entire stop/restart workload. The [30-row routed table](routed.csv) includes sample deviations for throughput and p95, plus CPU, errors and health timings. Counts per backend and failures are means per run. The matched evaluation used a 65,536 soft file-descriptor limit for the benchmark job. A preliminary 1,024-limit attempt exhausted descriptors at 500 clients and was archived separately; its results are excluded.

In all 27 routed Python IP-hash trials, the client selected backend1 before the outage. Stopping backend2 demonstrates how this client behaves when a different backend fails. Failover of its selected backend requires a separate trial.
