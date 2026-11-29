# Benchmark results

This directory contains a small JSON/CSV failure-test fixture used by
the automated quality checks:

- `failure/submitted-46240895411/rr/c50.json`
- `failure/submitted-46240895411/rr/c50.csv`

Full experiment outputs, logs, and generated plots are stored separately
and can be regenerated using the benchmark scripts.

## Recorded experiments

| Test | Coverage |
|---|---|
| Round Robin baseline | 50/200/500 clients, 60 seconds, 3 paired repetitions |
| Least Connections baseline | 50 clients, 10 seconds, 1 paired repetition |
| IP Hash baseline | 50 clients, 10 seconds, 1 paired repetition |
| Docker failure/recovery | Backend shutdown and restart |
| Routed HAProxy tests | 3 network profiles, 3 algorithms, 3 loads, 3 repetitions |

Not all raw experiment files are committed. The routed experiments do
not constitute matched Python-versus-HAProxy routed comparisons.

See [benchmark findings](../../docs/benchmark/local-findings.md)
and [methodology](../../docs/benchmark/methodology.md).
