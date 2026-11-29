# Friend 2 handoff

## Scope and preservation

All development after consolidation was on `backends-bench`. The branch fast-forwarded from `0c83862` through the three PR #6 commits (`6e69e9e`, `420fa08`, `1cc0f95`). The consolidation changed no historical result. Both the original tip and the replacement branch contain tree `edb4ac94ef851907e241dc18bb420982efa704e7` at `results/benchmarks/failure/submitted-46240895411`. A pre-switch backup was compared against all 34 initially untracked files; the archived prototype was checked at its new path. The task brief and editor backup remain local.

Before consolidation there were two independent branch names for Aazan's benchmark work, standalone learning scripts, locally generated summaries and a fixed-container prototype. The baseline and timed runners now have separate entry points, the archived scripts retain their learning history, and earlier local results have been preserved in Git. [Per-file inventory](../../tools/benchmark/README.md)

```text
backends/
  nginx/                         application, Dockerfile, Nginx configuration
  haproxy/                       round robin, least connections, source configs
tools/benchmark/
  failure.py, failure_report.py  timed workload, validation, statistics, plots
  routed.sh, verify_backends.py  lab orchestration and published-port checks
  experiment.py, experiment_report.py, graphs_v2.py   steady-state comparisons and reports
  batch.py, run.py, report.py    ApacheBench tools
  tests/, archive/, README.md
docs/benchmark/                  methodology and handoff
results/benchmarks/
  automated/, experiments/, reports/        earlier local work
  failure/submitted-46240895411/             historical nine-run dataset
  failure/diagnostics-46245890727/           instrumented replay and selected source
.github/workflows/failure-benchmark.yml
LEARNING_MAP.md
```

## Branch inventory before cleanup

GitHub identifies Aazan as the author of PRs #3, #5, #6 and #7. The team explicitly approved deleting only the two obsolete refs below after preservation checks. Remote refs were refreshed before the fast-forward. Mushaf subsequently merged PR #6 at `dbeeba9`. PR #7 remains the review branch for the additional work. [PR #6](https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/pull/6) · [PR #7](https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/pull/7)

| Branch | Before cleanup | Decision and reason |
|---|---|---|
| backends-bench | local and remote | KEEP. Sole working branch and PR #7 head. |
| main | local and remote | DO-NOT-TOUCH. Team integration. |
| AA_branch1 | remote | DO-NOT-TOUCH. Abbas's network contribution. |
| backend | local and remote | DO-NOT-TOUCH. Shared skeleton, outside cleanup approval. |
| health-checks | remote | DO-NOT-TOUCH. Teammate-owned. |
| lb-core | remote | DO-NOT-TOUCH. Teammate-owned. |
| benchmark/timed-backend-failure | local and remote, 1cc0f95 | DELETE-ELIGIBLE. All commits preserved on backends-bench and main; #6 merged. |
| revert-backend-direct-commits | local and remote, 6c17aa6 | DELETE-ELIGIBLE. Aazan's merged PR #3; all commits reachable from main. |

## Verification

- `python3 -m py_compile tools/benchmark/*.py tools/benchmark/archive/*.py tools/benchmark/tests/*.py backends/nginx/app.py` and `python3 -m unittest discover -s tools/benchmark/tests -v` pass. The tests cover selection, transport and HTTP categories, retry trace phase boundaries, cleanup, event ordering, CSV agreement and sample SD.
- `python3 tools/benchmark/verify_backends.py` passed locally and with freshly built CI Docker services. All three sent backend identities, healthy responses, close headers and EOF. Local median root times were approximately 2, 104 and 503 ms; health times were approximately 2, 2 and 4 ms.
- `haproxy -c -f CONFIG` and `SLB_PORT=8080 haproxy -c -f CONFIG` passed for all three configurations. The reference defaults to 8081. Live GET and keep-alive closure were previously verified for both ports.
- A local selected-victim smoke trial restored service. Interrupting another local run after the stop released the frontend and all three backend listeners. Dedicated CI Docker trials verified command timing, DOWN/UP transitions and successful postflight for all three backends.
- The team's private topology passed all 34 routing checks and the routed launcher checks reachability to each container from client and lb. The Python-vs-HAProxy baseline suite remains separate. Matched Python failure trials and packet captures belong to joint team work; neither is used as HAProxy evidence.

[Measurement caveats](methodology.md) · [Learning map](../../LEARNING_MAP.md)

## Completion evidence

| Item | Verified outcome |
|---|---|
| Docker, HAProxy and automated interruption | PASS. Published ports, independent delays, HTTP close/EOF and actual selected-backend recovery were exercised. |
| Routed repeat matrix | PASS. Nine jobs completed 81 full trials. Normal, 100 ms delay and 10 Mbit/s profiles each cover three algorithms, three concurrencies and three repeats. |
| Results and dashboards | PASS. All raw per-run CSVs and JSONs were checked; all 162 statistical rows were regenerated. Nine matrix dashboards and three diagnostic dashboards opened in Firefox with the expected phase tables and links. |
| Outage diagnosis | PASS for the instrumented replay. All 416 observed 503s were accepted before DOWN and ended after three backend2 connection retries. The exact cause of the original 471 grouped outcomes remains UNVERIFIED because historical server traces do not exist. |
| Shared dependencies | No routed trial outstanding. Python failure-performance comparison and PCAP capture were outside this HAProxy submission. |

The routed suite lives at `results/benchmarks/failure/routed-46245670337/{normal,delay,bandwidth}/{rr,leastconn,iphash}/`. Each leaf contains nine raw JSON/CSV pairs, its own statistics and an offline dashboard. The matrix root contains the combined phase statistics and PNG plot. [Routed results](../../results/benchmarks/failure/routed-46245670337/README.md) · [Routed workflow](https://github.com/RED-Mushaf-Ali-Mir/Software-Load-Balancer-With-Health-Checks/actions/runs/46245670337) · [Diagnostic results](../../results/benchmarks/failure/diagnostics-46245890727/README.md)
