"""Audit the fixed-backend2 routed matrix; --run fills missing repetitions."""
import argparse
import fcntl
import hashlib
import json
import platform
import resource
import subprocess
from itertools import product
from pathlib import Path

from experiment import ALGORITHMS, ROOT
from failure_report import validate

PROFILES = ("normal", "delay", "bandwidth")
LOADS = (50, 200, 500)
REPEATS = (1, 2, 3)


def completed(folder, implementation, resume):
    found = set()
    proxy_digest = hashlib.sha256((ROOT / "src/proxy.py").read_bytes()).hexdigest()
    for path in sorted(folder.rglob("c*-r*.json")):
        r = json.loads(path.read_text())
        validate(r, path.with_suffix(".csv"))
        key = (r["network_profile"], r["algorithm"], r["concurrency"], r["repetition"])
        if (r["implementation"] != implementation or r["backend"] != "docker"
                or r["target_duration_s"] != 60 or r["scheduled_stop_s"] != 30
                or r["scheduled_restart_s"] != 45 or r["victim_policy"] != "backend2"
                or r["victim"] != "backend2" or not r["postflight_all_up"]
                or r["min_sampled_in_flight"] != r["concurrency"]
                or not r["down_window_routes"] or r["down_window_routes"].get("backend2")
                or key in found):
            raise ValueError(f"Unexpected workload or duplicate at {path}")
        if resume and (r.get("host") != platform.node() or r.get("proxy_sha256") != proxy_digest
                       or r.get("fd_limit") != resource.getrlimit(resource.RLIMIT_NOFILE)[0]):
            raise ValueError(f"Host, source or descriptor limit differs at {path}; use a separate output folder.")
        found.add(key)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--implementation", choices=("python", "haproxy"), default="python")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    folder = args.folder.resolve()
    if args.run:
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / ".matrix.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                parser.exit(1, "A matrix run is already writing to this folder.\n")
            sweep(folder, args)
    else:
        sweep(folder, args)


def sweep(folder, args):
    expected = set(product(PROFILES, ALGORITHMS, LOADS, REPEATS))
    seen = completed(folder, args.implementation, args.run)
    if seen - expected:
        raise ValueError("Unexpected profile, algorithm, load or repetition")
    print(f"{len(seen)} / {len(expected)} validated", flush=True)
    if args.run:
        for profile, algo in product(PROFILES, ALGORITHMS):
            missing = {r: [c for c in LOADS if (profile, algo, c, r) not in seen]
                       for r in REPEATS}
            # A fresh condition runs all repetitions against the same warm services.
            first = 1
            while first <= len(REPEATS):
                loads = missing[first]
                end = first + 1
                while end <= len(REPEATS) and missing[end] == loads:
                    end += 1
                if loads:
                    subprocess.run(["bash", "tools/benchmark/routed.sh", profile,
                                    "--implementation", args.implementation, "--algo", algo,
                                    "--first-repeat", str(first), "--repeats", str(end - first),
                                    "--concurrency", *map(str, loads), "--output", str(folder)],
                                   cwd=ROOT, check=True)
                first = end
        if completed(folder, args.implementation, True) != expected:
            raise RuntimeError("Missing results after sweep")
        print("81 / 81 validated")


if __name__ == "__main__":
    main()
