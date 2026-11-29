# Aazan's learning map

Read the [team contract](docs/interfaces.md) first. Use a single run's JSON and phase CSV side by side as you trace the code.

1. [Lab.create](tools/benchmark/failure.py) creates the three disposable services and registers cleanup. Follow the fixed 0/100/500 ms delays into the [backend GET handler](backends/nginx/app.py).
2. [verify](tools/benchmark/verify_backends.py) measures identity, health latency and socket EOF through Nginx. Compare the connection directives in the [Nginx template](backends/nginx/default.conf.template).
3. [ready and select_victim](tools/benchmark/failure.py) wait for three healthy identities and record where the source IP routes before selecting a victim.
4. [snapshot](tools/benchmark/failure.py) reads HAProxy's runtime stats socket. Compare frontend sessions with the generator's outstanding requests.
5. [measure](tools/benchmark/failure.py) keeps traffic running while stopping and restoring one backend. Find scheduled time, command completion, observed health, and wholly-down routing in the JSON.
6. [classify](tools/benchmark/failure.py) distinguishes HTTP errors from an invalid success body. Look at baseline errors before interpreting outage impact.
7. [validate and summarize](tools/benchmark/failure_report.py) reconcile exports and compute per-phase means and sample SD. Read the [tests](tools/benchmark/tests/test_failure.py) for examples.
8. [benchmark](tools/benchmark/experiment.py) compares steady-state Python and HAProxy GET handling. The [historical results](results/benchmarks/failure/submitted-46240895411/README.md) document the separate HAProxy failure workload.

[Runnable commands](tools/benchmark/README.md) · [Measurement definitions](docs/benchmark/methodology.md) · [Results index](results/benchmarks/README.md)

For the final data, start with the [routed plot and matrix](results/benchmarks/failure/routed-46245670337/README.md), then trace one example through the [instrumented 500-client JSON](results/benchmarks/failure/diagnostics-46245890727/loopback/rr/c500-r1.json).
