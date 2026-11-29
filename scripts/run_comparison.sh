#!/usr/bin/env bash
# Baseline only: custom Python LB vs HAProxy, no backend killed.
# Run from any folder after starting all three backends on 9001-9003.
set -euo pipefail
mode="${1:-}"
case "$mode" in
 smoke) algos=(rr); loads=(50); duration=10; repeats=1; extra=(--allow-partial);;
 rr|leastconn|iphash) algos=("$mode"); loads=(50 200 500); duration=60; repeats=3; extra=();;
 final) algos=(rr leastconn iphash); loads=(50 200 500); duration=60; repeats=3; extra=();;
 *) echo 'Usage: bash run_comparison.sh smoke|rr|leastconn|iphash|final' >&2; exit 2;;
esac
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$repo"
if [[ $(git branch --show-current) == main ]]; then
 echo 'Refusing to run benchmarks on main. Use your working branch.' >&2; exit 2
fi
for file in tools/benchmark/experiment.py tools/benchmark/plot_compare.py; do
 test -f "$file" || { echo "Missing required benchmark tool: $file" >&2; exit 2; }
done
python3 - <<'PY'
import socket,urllib.request
for port in (9001,9002,9003):
 try:
  with urllib.request.urlopen('http://127.0.0.1:%s/health'%port,timeout=3) as r:
   assert r.status==200 and r.read().strip()==b'OK',f'Backend {port} unhealthy'
 except Exception as e: raise SystemExit(f'Cannot run experiment: backend {port} is not ready: {e}')
for port in (8080,8081):
 with socket.socket() as s:
  s.settimeout(.3)
  if s.connect_ex(('127.0.0.1',port))==0:
   raise SystemExit(f'Cannot run: port {port} in use. Stop the load balancer listening there first.')
print('Preflight OK: three backends healthy; LB ports 8080/8081 free')
PY
for algo in "${algos[@]}"; do
 for c in "${loads[@]}"; do
  echo "===== TEST $algo | $c clients | $duration seconds | $repeats repetitions per implementation ====="
  python3 tools/benchmark/experiment.py --algo "$algo" --concurrency "$c" --duration "$duration" --repeats "$repeats"
 done
done
python3 tools/benchmark/plot_compare.py --duration "$duration" --repeats "$repeats" "${extra[@]}"
echo 'Comparisons: results/benchmarks/reports/paired_baseline/ (CSV + 4 PNGs)'
echo 'This is a local baseline comparison, NOT matched network/failure tests.'
