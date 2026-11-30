# Measurement inventory

GitHub main and local HEAD both pointed to 06f7ac98b00ea99542be06c89370c16f44ada18e during the finalization audit. The presentation driver, visualizer, evidence package and HTTP corrections were local working-tree changes. For a team handoff, record the accepted commit before distributing that version.

| Evidence | Coverage | How to verify |
|---|---|---|
| Steady-state loopback | 9 conditions × 3 pairs = 54 measured runs of the historical proxy and HAProxy | Validate experiment JSON with the paired collector. The [summary](evidence/metrics.csv) reports three repetitions per implementation and condition. |
| Timed loopback outage | 3 Python and 3 HAProxy round-robin trials at 50 clients | Validate the corresponding JSON and CSV with the failure report checker. The [timeline](evidence/failure-timeline.png) plots measured stop, DOWN, restart and UP. |
| Historical Docker HAProxy | 27 routed conditions × 3 repetitions = 81 | Audit the archived routed directory with routed_matrix.py and --implementation haproxy. |
| Docker Python presentation | Team-observed run and final six-stage launcher rehearsal | Counts were 2/2/2, 3/0/3 and 2/2/2. The final launcher repeated the counts with real Docker services and verified cleanup on the evaluation laptop. |
| Routed Python under continuous load | 81 validated 60-second trials on the evaluation laptop | Audit the raw output with routed_matrix.py; see [summary](evidence/routed.csv). |
| Same-host routed HAProxy controls | 9 validated round-robin trials at 50 clients across three profiles | Identical stop/restart schedule and fixed victim; three repetitions per profile. |

On the development laptop the raw paired archive is in `~/slb-bench-GdkDbqSM` and the historical routed data is in the candidate checkout under `results/benchmarks/failure/routed-46245670337`. For example, the 50-client least-connections means in the compact table come from the six measurements in `experiments/20261130_021333_bb931e/results.json` in the paired archive. Give teammates access to those archives through the agreed course handoff before submission.

The measured proxy SHA-256 is `e3583e95942103ff49fe342b26650818377b0adece53dc4046842c74e754410c`. Numbers retain that version label. For direct performance claims on the corrected proxy, repeat the relevant cells and same-host HAProxy controls. The historical routed hosts and the presentation laptop can differ. The three members should review their respective components, rehearse from the accepted checkout, and confirm course approval for the team arrangement.


A portable archive of the 54 original steady-state rows, six timed failure runs and 81 historical routed runs is available locally at `~/slb-bench-GdkDbqSM/course-evidence.tar.gz` (85,561 bytes). Its 184 entries were verified byte-for-byte against the source files. SHA-256: `5f53c577788b01e135fee77a57f454a02414e4432f817c1c92e38735a4e3cb79`. The archive contains measurement records, phase CSVs and environment details. Transfer and receipt by the other teammates still require team confirmation.

## Corrected proxy control

The corrected working copy (proxy SHA-256 `09677d6c85d711ea2ad3563cbe47bf942db9bc06fa9d7101487c15ca2d7444c9`) received a fresh 50-client round-robin control: three 60-second pairs on private loopback, fresh connections and backend delays of 0/100/500 ms. These six measurements are separate from the 54 historical runs.

| Implementation | Successful req/s (mean ± SD) | p95 ms (mean ± SD) | Mean error rate |
|---|---:|---:|---:|
| python | 246.23 ± 0.08 | 502.84 ± 0.08 | 0.00% |
| haproxy | 246.96 ± 0.10 | 502.19 ± 0.05 | 0.00% |

Local control archive: `~/slb-final-control-rDILxavM/20261130_172802_bbb301/results.json`. This single load checks the revised proxy; it does not extend routed coverage.

## Routed archive handoff

The separate submission archive `routed-measurements.tar.gz` holds the 90 new run JSONs and their 90 matching phase CSVs. All entries were verified against their originals. Its SHA-256 is `bce14e5ecf3500cd8706a2c2f773ca32d986e6aa986a40098643105c095ed1fa`. The source and evidence archives are ready for teammate review.

The request viewer adds optional proxy trace logging after the routed measurements. The archived runs identify the measured proxy by its recorded source digest.
