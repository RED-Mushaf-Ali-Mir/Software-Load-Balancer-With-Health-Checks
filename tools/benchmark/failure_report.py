"""Validate a failure experiment's JSON and CSV, then render its offline dashboard."""
import argparse
import csv
import json
import math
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
    for row, record in zip(rows, exported):
        for key, value in row.items():
            expected = json.dumps(value) if key == "errors" else str(value) if value is not None else ""
            if record[key] != expected:
                raise ValueError(f"CSV differs from JSON: {csv_path} {row['phase']} {key}")
        if sum(row[b] for b in BACKENDS) != row["successful"] or sum(row["errors"].values()) != row["failed"]:
            raise ValueError(f"Request counts disagree in {csv_path}")
        if not math.isclose(row["req_s"] * (row["end_s"] - row["start_s"]), row["successful"]):
            raise ValueError(f"Throughput disagrees with count in {csv_path}")
        if row["successful"] and not 0 <= row["p50_ms"] <= row["p95_ms"] <= row["p99_ms"]:
            raise ValueError(f"Invalid latency percentiles in {csv_path}")
    if ([r["start_s"] for r in rows[1:]] != [0] + [r["end_s"] for r in rows[1:-1]]
            or rows[-1]["end_s"] != data["duration_s"]):
        raise ValueError(f"Phase boundaries disagree in {csv_path}")
    for key in (*BACKENDS, "successful", "failed"):
        if rows[0][key] != sum(row[key] for row in rows[1:]):
            raise ValueError(f"Phase totals disagree in {csv_path}: {key}")


def display(value):
    if value is None:
        return "—"
    return f"{value:,.2f}" if isinstance(value, float) else escape(str(value))


def render(folder):
    sections = []
    for path in sorted(folder.glob("c*.json"), key=lambda p: int(p.stem[1:])):
        data = json.loads(path.read_text())
        validate(data, path.with_suffix(".csv"))
        cells = ("phase", "start_s", "end_s", "req_s", "p50_ms", "p95_ms", "p99_ms",
                 *BACKENDS, "failed")
        header = ("Phase", "Start (s)", "End (s)", "Req/s", "p50 ms", "p95 ms", "p99 ms",
                  "Backend 1", "Backend 2", "Backend 3", "Failed")
        table = "<tr>" + "".join(f'<th scope="col">{h}</th>' for h in header) + "</tr>"
        for row in data["phases"]:
            table += "<tr>" + "".join(f"<td>{display(row[k])}</td>" for k in cells) + "</tr>"
        sections.append(
            f"<section><h2>{data['concurrency']} concurrent requests</h2>"
            f"<p>HAProxy {escape(data['algorithm'])} · {escape(data['backend'])} backends · "
            f"{data['duration_s']} seconds</p>"
            f"<p>Down detected in {data['down_s']-data['stop_s']:.2f} s · "
            f"Up detected in {data['up_s']-data['restart_s']:.2f} s · "
            f"HAProxy CPU {data['lb_cpu_percent']:.1f}% of one core</p>"
            f"<p>Minimum sampled outstanding requests {data['min_sampled_in_flight']} · "
            f"HAProxy frontend sessions (p05 / median) {data['frontend_sessions_p05']:.0f} / "
            f"{data['frontend_sessions_p50']:.0f}</p>"
            f"<div><table>{table}</table></div><p><a href='{path.stem}.csv'>Phase CSV</a> · "
            f"<a href='{path.name}'>Full metrics (JSON)</a></p></section>"
        )
    if not sections:
        raise ValueError(f"No run files in {folder}")
    html = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>HAProxy failure experiment</title>
<style>body{font:16px/1.5 system-ui;color:#172532;margin:2rem auto;max-width:76rem;padding:0 1rem}
section{border-top:2px solid #35725f;margin:2rem 0}div{overflow:auto}table{border-collapse:collapse}
td,th{padding:.45rem .65rem;text-align:right;border-bottom:1px solid #ccd5d2}th:first-child,td:first-child{text-align:left}</style>
<h1>HAProxy failure experiment</h1><p>Backend 2 stops at 30 s and restarts at 45 s.
Phase totals use request completion time. Rates and latency percentiles use successful responses.</p>"""
    (folder / "dashboard.html").write_text(html + "".join(sections) + "</html>\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    render(parser.parse_args().folder)
