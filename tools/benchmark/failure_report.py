"""Validate a failure experiment's JSON and CSV, then render its offline dashboard."""
import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from statistics import mean, stdev
from html import escape
from pathlib import Path

PHASES = ("all", "baseline", "detecting", "down", "recovering", "restored")
BACKENDS = ("backend1", "backend2", "backend3")


def validate(data, csv_path):
    rows = data["phases"]
    with csv_path.open(newline="") as stream:
        exported = list(csv.DictReader(stream))
    if [r["phase"] for r in rows] != list(PHASES) or len(exported) != len(rows):
        raise ValueError(f"Missing phases in {csv_path}")
    if "victim" in data:
        if any(record.get(k) != data[k] for record in exported for k in ("run_id","victim")):
            raise ValueError("CSV run identity mismatch")
        if not (data["scheduled_stop_s"] <= data["stop_s"] <= data["stop_completed_s"]
                <= data["restart_s"] <= data["restart_completed_s"]
                and data["scheduled_restart_s"] <= data["restart_s"]
                and data["stop_s"] < data["down_s"] < data["restart_s"] < data["up_s"] < data["duration_s"]):
            raise ValueError("Invalid event ordering")
        observed = Counter()
        for item in data["errors_by_observation"]:
            if not 0 <= item["observation"] < len(data["health_transitions"]):
                raise ValueError("Unknown health observation")
            observed[item["category"]] += item["count"]
        if observed != Counter(rows[0]["errors"]):
            raise ValueError("Observed health/error totals disagree")
    for row, record in zip(rows, exported):
        for key, value in row.items():
            expected = json.dumps(value) if key == "errors" else str(value) if value is not None else ""
            if record[key] != expected:
                raise ValueError(f"CSV differs from JSON: {csv_path} {row['phase']} {key}")
        if sum(row[b] for b in BACKENDS) != row["successful"] or sum(row["errors"].values()) != row["failed"]:
            raise ValueError(f"Request counts disagree in {csv_path}")
        if row["end_s"] <= row["start_s"] or any(row[k] < 0 for k in (*BACKENDS, "successful", "failed")):
            raise ValueError(f"Invalid phase counts or boundaries in {csv_path}")
        if not math.isclose(row["req_s"] * (row["end_s"] - row["start_s"]), row["successful"]):
            raise ValueError(f"Throughput disagrees with count in {csv_path}")
        if row["successful"] and not 0 <= row["p50_ms"] <= row["p95_ms"] <= row["p99_ms"]:
            raise ValueError(f"Invalid latency percentiles in {csv_path}")
    if ([r["start_s"] for r in rows[1:]] != [0] + [r["end_s"] for r in rows[1:-1]]
            or rows[-1]["end_s"] != data["duration_s"]):
        raise ValueError(f"Phase boundaries disagree in {csv_path}")
    phase_errors = Counter()
    for row in rows[1:]:
        phase_errors.update(row["errors"])
    if phase_errors != Counter(rows[0]["errors"]):
        raise ValueError("Phase error categories do not reconcile")
    for key in (*BACKENDS, "successful", "failed"):
        if rows[0][key] != sum(row[key] for row in rows[1:]):
            raise ValueError(f"Phase totals disagree in {csv_path}: {key}")


def display(value):
    if value is None:
        return "—"
    return f"{value:,.2f}" if isinstance(value, float) else escape(str(value))


def summarize(runs):
    dimensions = ("implementation", "algorithm", "backend", "network_profile", "concurrency",
                  "victim_policy", "victim", "target_duration_s")
    groups = defaultdict(list)
    ids = set()
    for run in runs:
        if run["run_id"] in ids:
            raise ValueError("Duplicate run ID")
        ids.add(run["run_id"])
        for row in run["phases"]:
            key = tuple(run[k] for k in dimensions) + (row["phase"],)
            values = dict(row)
            if row["phase"] == "all" and "lb_cpu_percent" in run:
                values.update(lb_cpu_percent=run["lb_cpu_percent"],
                              detection_s=run["down_s"] - run["stop_s"],
                              recovery_s=run["up_s"] - run["restart_s"])
            groups[key].append(values)
    result = []
    for key, rows in sorted(groups.items()):
        summary = dict(zip((*dimensions, "phase"), key), repetitions=len(rows))
        for metric in ("req_s", "p50_ms", "p95_ms", "p99_ms", "failed", *BACKENDS,
                       "lb_cpu_percent", "detection_s", "recovery_s"):
            values = [row[metric] for row in rows if row.get(metric) is not None]
            summary[metric + "_mean"] = mean(values) if values else None
            summary[metric + "_sd"] = stdev(values) if len(values) > 1 else None
        result.append(summary)
    return result


def render(folder, check_only=False):
    files = sorted(folder.glob("c*.json"), key=lambda p: (int(p.stem[1:].split("-")[0]), p.stem))
    if not files:
        raise ValueError(f"No run files in {folder}")
    sections = []
    runs = []
    for path in files:
        data = json.loads(path.read_text())
        validate(data, path.with_suffix(".csv"))
        if check_only:
            continue
        if "victim" in data:
            runs.append(data)
        cells = ("phase", "start_s", "end_s", "req_s", "p50_ms", "p95_ms", "p99_ms",
                 *BACKENDS, "failed", "errors")
        header = ("Phase", "Start (s)", "End (s)", "Req/s", "p50 ms", "p95 ms", "p99 ms",
                  "Backend 1", "Backend 2", "Backend 3", "Failed", "Error categories")
        table = "<tr>" + "".join(f'<th scope="col">{h}</th>' for h in header) + "</tr>"
        for row in data["phases"]:
            table += "<tr>" + "".join(f"<td>{display(row[k])}</td>" for k in cells) + "</tr>"
        timeline = ""
        if "health_transitions" in data:
            timeline = "<details><summary>Control timing and observed backend health</summary>"
            for operation, issued in (("stop", "stop_s"), ("restart", "restart_s")):
                timeline += (f"<p>{operation.title()} scheduled {data['scheduled_'+operation+'_s']:.2f} s, "
                             f"issued {data[issued]:.2f} s, command completed {data[operation+'_completed_s']:.2f} s.</p>")
            timeline += f"<p>Longest sampling gap {data['max_monitor_gap_s']:.3f} s.</p><ol>"
            for i, observation in enumerate(data["health_transitions"]):
                failures = {e["category"]:e["count"] for e in data["errors_by_observation"]
                            if e["observation"] == i}
                timeline += (f"<li>{observation['t_s']:.3f} s · {display(observation['health'])}"
                             f" · subsequent errors {display(failures)}</li>")
            timeline += "</ol></details>"
        impl = escape(data.get("implementation", "haproxy"))
        sessions = data.get("frontend_sessions_p50")
        session_text = (f" · frontend sessions (p05 / median) {data['frontend_sessions_p05']:.0f} / {sessions:.0f}"
                        if sessions is not None else "")
        sections.append(
            f"<section><h2>{data['concurrency']} concurrent requests</h2>"
            f"<p>Victim {escape(data.get('victim', 'backend2'))} · repetition {data.get('repetition', 1)} · {escape(data.get('network_profile', 'loopback'))}</p>"
            f"<p>{impl} {escape(data['algorithm'])} · {escape(data['backend'])} backends · "
            f"{data['duration_s']:.2f} seconds</p>"
            f"<p>Down detected in {data['down_s']-data['stop_s']:.2f} s · "
            f"Up detected in {data['up_s']-data['restart_s']:.2f} s · "
            f"Proxy CPU {data['lb_cpu_percent']:.1f}% of one core</p>"
            f"<p>Minimum sampled outstanding requests {data['min_sampled_in_flight']}{session_text}</p>"
            f"{timeline}<div><table>{table}</table></div><p><a href='{path.stem}.csv'>Phase CSV</a> · "
            f"<a href='{path.name}'>Full metrics (JSON)</a></p></section>"
        )
    if check_only:
        return
    if any(parent.name == "submitted-46240895411" for parent in (folder, *folder.parents)):
        raise ValueError("Use --check for the immutable submitted dataset")
    html = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Load balancer failure experiment</title>
<style>body{font:16px/1.5 system-ui;color:#172532;margin:2rem auto;max-width:76rem;padding:0 1rem}
section{border-top:2px solid #35725f;margin:2rem 0}div{overflow:auto}table{border-collapse:collapse}
td,th{padding:.45rem .65rem;text-align:right;border-bottom:1px solid #ccd5d2}th:first-child,td:first-child{text-align:left}</style>
<h1>Load balancer failure experiment</h1><p>Baseline failures precede the stop command. DOWN and UP times are polling observations.
Phase totals use request completion time. Rates and latency percentiles use successful responses.</p>"""
    if runs:
        summary = summarize(runs)
        with (folder / "statistics.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=summary[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(summary)
        sections.append('<a href="statistics.csv">Per-phase means and sample standard deviations</a>')
        for run in runs:
            peak = max(row["req_s"] for row in run["phases"]) or 1
            bars = "".join(f'<li>{escape(row["phase"])} <meter min="0" max="{peak}" value="{row["req_s"]}"></meter> {row["req_s"]:.1f} req/s</li>'
                           for row in run["phases"][1:])
            sections.append(f'<h3>{escape(run["run_id"])} · phase throughput</h3><ul>{bars}</ul>')
    (folder / "dashboard.html").write_text(html + "".join(sections) + "</html>\n")


def matrix_report(folder):
    """Summarize a reviewed three-profile matrix. Matplotlib is only needed here."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    runs = []
    for path in sorted(folder.rglob("c*-r*.json")):
        run = json.loads(path.read_text())
        validate(run, path.with_suffix(".csv"))
        runs.append(run)
    rows = summarize(runs)
    totals = [row for row in rows if row["phase"] == "all"]
    profiles = ("normal", "delay", "bandwidth")
    algorithms = ("rr", "leastconn", "iphash")
    expected = {(p, a, c, r) for p in profiles for a in algorithms
                for c in (50, 200, 500) for r in (1, 2, 3)}
    actual = {(r["network_profile"], r["algorithm"], r["concurrency"], r["repetition"]) for r in runs}
    if actual != expected or len(runs) != len(expected):
        raise ValueError("Expected exactly three repetitions of all 27 routed configurations")
    implementations = {r["implementation"] for r in runs}
    if implementations not in ({"haproxy"}, {"python"}):
        raise ValueError("Summarize one load balancer per matrix")
    name = "HAProxy" if implementations == {"haproxy"} else "Python"
    if any(r["target_duration_s"] != 60 or r["backend"] != "docker" or r["victim"] != "backend2"
           or r["victim_policy"] != "backend2" for r in runs):
        raise ValueError("Unexpected routed workload identity")
    with (folder / "statistics.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    fig, axes = plt.subplots(2, 3, figsize=(12, 6), sharex=True, sharey="row", layout="constrained")
    for col, algorithm in enumerate(algorithms):
        for i, metric in enumerate(("req_s", "p95_ms")):
            ax = axes[i, col]
            for profile in profiles:
                selected = sorted((r for r in totals if r["algorithm"] == algorithm
                                   and r["network_profile"] == profile), key=lambda r: r["concurrency"])
                ax.errorbar([r["concurrency"] for r in selected], [r[metric+"_mean"] for r in selected],
                            yerr=[r[metric+"_sd"] for r in selected], marker="o", capsize=4, label=profile)
            ax.grid(axis="y", alpha=.2)
            ax.set_xticks([50, 200, 500])
        axes[0,col].set_title({"rr":"Round robin","leastconn":"Least connections","iphash":"Source hash"}[algorithm])
        axes[1,col].set_xlabel("Concurrent clients")
    axes[0,0].set_ylabel("Successful requests/s")
    axes[1,0].set_ylabel("p95 latency (ms)")
    axes[0,0].legend()
    fig.suptitle(f"Routed {name} failure trials · mean ± sample SD across three runs")
    fig.savefig(folder / "performance.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--check", action="store_true", help="Validate without rewriting outputs")
    parser.add_argument("--matrix", action="store_true", help="Validate the full routed matrix, summarize and plot (requires matplotlib)")
    args = parser.parse_args()
    if args.matrix and args.check:
        parser.error("--matrix writes results; use --check alone for read-only validation")
    if args.matrix:
        matrix_report(args.folder)
    else:
        render(args.folder, args.check)
