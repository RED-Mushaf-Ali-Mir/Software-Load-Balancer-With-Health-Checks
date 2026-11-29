import argparse
import csv
from run import extract
from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parents[2]
CSV_FILE = ROOT / "results/benchmarks/automated/summary.csv"

parser = argparse.ArgumentParser()
parser.add_argument("--repeats", type=int, default=3)
args = parser.parse_args()

if args.repeats < 1:
    parser.error("--repeats must be at least 1")

sources = [p for p in (CSV_FILE, CSV_FILE.with_name("summary_v2.csv")) if p.exists()]
if not sources:
    raise SystemExit("No benchmark results found.")

rows = []
for source in sources:
    with source.open(newline="") as file:
        rows.extend(csv.DictReader(file))

groups = defaultdict(list)

for row in rows:
    non_2xx = row.get("non_2xx")
    if non_2xx is None:
        raw = CSV_FILE.parent / f"{row['name']}_c{row['concurrency']}_{row['timestamp']}.txt"
        if raw.is_file():
            output = raw.read_text()
            if "Complete requests:" in output:
                non_2xx = extract(r"^Non-2xx responses:\s+(\d+)", output, int) or 0
    if non_2xx is None or int(non_2xx) or int(row["failed"]) or row["requested"] != row["completed"]:
        print(f"Excluded {row['name']} {row['timestamp']} (failed={row['failed']}, non-2xx={non_2xx})")
        continue
    key = (row["concurrency"], row["requested"], row["name"])
    groups[key].append(row)

summaries = defaultdict(dict)

for (concurrency, requested, name), records in groups.items():
    # Use the most recent N runs for each configuration.
    records.sort(key=lambda r: r["timestamp"])
    selected = records[-args.repeats:]

    def avg(field):
        return mean(float(r[field]) for r in selected)

    rates = [float(r["throughput"]) for r in selected]

    summaries[(concurrency, requested)][name] = {
        "runs": len(selected),
        "rps": avg("throughput"),
        "min_rps": min(rates),
        "max_rps": max(rates),
        "sd_rps": stdev(rates) if len(rates) > 1 else 0,
        "p50": avg("p50_ms"),
        "p95": avg("p95_ms"),
        "p99": avg("p99_ms"),
        "failed": sum(int(r["failed"]) for r in selected),
    }

for (concurrency, requested), implementations in sorted(
    summaries.items(),
    key=lambda x: (int(x[0][0]), int(x[0][1]))
):
    print("\n" + "=" * 90)
    print("LOAD BALANCER BENCHMARK REPORT".center(90))
    print("=" * 90)
    print(f"Requests/run: {requested} | Concurrency: {concurrency}")
    print("Metrics are averages across the latest available runs.")
    print("-" * 90)

    print(
        f"{'Implementation':<18}"
        f"{'Runs':>6}"
        f"{'Req/s':>10}"
        f"{'p50 ms':>10}"
        f"{'p95 ms':>10}"
        f"{'p99 ms':>10}"
        f"{'Failed':>10}"
    )
    print("-" * 90)

    for name, data in sorted(implementations.items()):
        print(
            f"{name:<18}"
            f"{data['runs']:>6}"
            f"{data['rps']:>10.2f}"
            f"{data['p50']:>10.1f}"
            f"{data['p95']:>10.1f}"
            f"{data['p99']:>10.1f}"
            f"{data['failed']:>10}"
        )

    print("-" * 90)
    print("THROUGHPUT VARIABILITY")

    for name, data in sorted(implementations.items()):
        print(
            f"{name:<18} "
            f"min={data['min_rps']:.2f}  "
            f"max={data['max_rps']:.2f}  "
            f"sd={data['sd_rps']:.2f} req/s"
        )

    algorithms = set()
    for name in implementations:
        if name.startswith("python_"):
            algorithms.add(name.removeprefix("python_"))

    for algo in sorted(algorithms):
        python_name = f"python_{algo}"
        haproxy_name = f"haproxy_{algo}"

        if python_name in implementations and haproxy_name in implementations:
            python_rps = implementations[python_name]["rps"]
            haproxy_rps = implementations[haproxy_name]["rps"]

            if python_rps > 0:
                difference = (haproxy_rps / python_rps - 1) * 100
                print(f"\n{algo}: HAProxy throughput difference: {difference:+.2f}%")

    print("\nNote: Percentiles are averages of per-run percentiles,")
    print("not percentiles calculated from pooled requests.")
    print("Latest N runs may span different experiment sessions.")
    print("=" * 90)
