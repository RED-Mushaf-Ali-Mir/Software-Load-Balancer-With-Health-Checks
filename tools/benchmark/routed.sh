#!/usr/bin/env bash
# Start a disposable copy of the team topology. Docker stays on the host.
set -Eeuo pipefail
project=$(cd "$(dirname "$0")/../.." && pwd)
cd "$project"
usage() { echo 'Usage: routed.sh normal|delay|bandwidth [--check-only | --presentation [--visual] | benchmark options]' >&2; exit 2; }
case "${1:-}" in normal|delay|bandwidth) profile=$1; shift;; *) usage;; esac
stage_no=1
stage() { stage_no=$1; if [[ ${mode:-} == --presentation ]]; then printf '[%s/6] %s\n' "$1" "$2"; fi; }
hint() {
  case $stage_no in
    1) echo 'Check Docker image access and sudo docker info.';;
    2) echo 'Check the first failed namespace, route or bridge in the verifier output.';;
    3) echo 'Check container startup, routes to 10.10.4.x and the failed health URL.';;
    *) echo 'Read the proxy health transition and the latest reply in the terminal.';;
  esac
}
mode=${1:-}
if [[ $mode == --presentation && ${2:-} == --visual && $# == 2 ]]; then
  exec python3 tools/benchmark/viewer.py "$profile"
fi
if [[ $mode == --presentation || $mode == --check-only ]]; then
  [[ $# == 1 ]] || usage
fi
if [[ ${SLB_ROUTED_INNER:-} != "$$" ]]; then
  for tool in python3 docker ip ss tc ping unshare nsenter curl mount sysctl awk; do
    command -v "$tool" >/dev/null || { echo "[1/6] FAIL: missing $tool. See README prerequisites." >&2; exit 1; }
  done
  if [[ $mode == --presentation || $mode == --check-only ]]; then
    python3 -c 'import yaml' || { echo '[1/6] FAIL: install python3-yaml for the launcher interpreter.' >&2; exit 1; }
  fi
  docker info >/dev/null || { echo '[1/6] FAIL: check Docker access with sudo docker info.' >&2; exit 1; }
  [[ $EUID == 0 ]] || { echo '[1/6] FAIL: run the launcher with sudo for network namespaces.' >&2; exit 1; }
  unshare --net --mount true || { echo '[1/6] FAIL: check namespace permissions with sudo unshare --net true.' >&2; exit 1; }
  if [[ $mode == --check-only ]]; then echo '[1/6] Environment PASS (preflight only)'; exit; fi
  stage 1 'Environment PASS'
fi
# A private network and mount namespace prevents collisions with teammates' labs.
if [[ ${SLB_ROUTED_INNER:-} != "$$" ]]; then
  # Build before isolation: Docker BuildKit authenticates using host DNS.
  SLB_IMAGE="slb-routed-$(cat /proc/sys/kernel/random/uuid)"
  export SLB_IMAGE
  finish_host() {
    local status=$?
    trap - EXIT
    stage 6 'Checking run-owned cleanup'
    if [[ ${built:-0} == 1 ]]; then
      local remaining
      if remaining=$(docker ps -aq --filter "label=slb.run=$SLB_IMAGE"); then
        # Covers an interrupt between Docker creation and recording its container ID.
        for id in $remaining; do
          docker rm -f "$id" >/dev/null || { echo "[6/6] FAIL: cleanup of owned $id failed." >&2; (( status != 0 )) || status=1; }
        done
      else
        echo "[6/6] FAIL: cannot verify owned containers; check sudo docker info." >&2
        (( status != 0 )) || status=1
      fi
    fi
    if docker image inspect "$SLB_IMAGE" >/dev/null 2>&1; then
      docker image rm "$SLB_IMAGE" >/dev/null || { echo '[6/6] FAIL: inspect the temporary image' "$SLB_IMAGE" >&2; (( status != 0 )) || status=1; }
    fi
    if (( status == 0 )); then
      stage 6 'Cleanup PASS'
      if [[ $mode == --presentation ]]; then echo 'RESULT: PASS'; fi
    else
      echo "RESULT: FAIL (exit $status). See the last stage and diagnostic above." >&2
    fi
    exit "$status"
  }
  trap finish_host EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  docker build -t "$SLB_IMAGE" -f "$project/backends/nginx/dockerfile" "$project/backends/nginx"
  built=1
  unshare --net --mount --propagation private bash -c 'export SLB_ROUTED_INNER=$$; exec "$@"' bash "$project/tools/benchmark/routed.sh" "$profile" "$@"
  exit
fi
if [[ $mode == --presentation ]]; then
  trap 'echo "[$stage_no/6] FAIL: $(hint)" >&2' ERR
fi
mkdir -p /run/netns
mount -t tmpfs tmpfs /run/netns
docker info >/dev/null
stage 2 'Creating routed topology'
network/setup.sh
network/routing.sh
network/verify.sh || { echo '[2/6] FAIL: inspect the first failed verification and routing.sh output.' >&2; exit 1; }
stage 2 'Routed topology PASS'
stage 3 'Connecting Docker backends'
tmp=$(mktemp -d)
anchors=()
cleanup() {
  local status=$?
  trap - EXIT
  for id in "${anchors[@]}"; do
    docker rm -f "$id" >/dev/null || { echo "Cleanup failed for owned holder $id" >&2; (( status != 0 )) || status=1; }
  done
  rm -f "$tmp/context.json" "$tmp/docker"
  rmdir "$tmp" || { (( status != 0 )) || status=1; }
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
# Containers share a persistent network namespace so killing the app leaves
# routes and tc settings intact. Each backend namespace forwards one /30.
for i in 1 2 3; do
  ns=backend$i
  base=$((4*(i-1)))
  id=$(docker run --label "slb.run=$SLB_IMAGE" --network none -d "$SLB_IMAGE" sleep infinity)
  anchors+=("$id")
  pid=$(docker inspect --format '{{.State.Pid}}' "$id")
  ip -n "$ns" link add app0 type veth peer name app1
  ip -n "$ns" link set app1 netns "$pid"
  ip -n "$ns" addr add "10.10.4.$((base+1))/30" dev app0
  ip -n "$ns" link set app0 up
  nsenter -t "$pid" -n ip addr add "10.10.4.$((base+2))/30" dev app1
  nsenter -t "$pid" -n ip link set app1 up
  nsenter -t "$pid" -n ip route replace default via "10.10.4.$((base+1))"
  ip netns exec "$ns" sysctl -q -w net.ipv4.ip_forward=1
  ip -n r2 route add "10.10.4.$base/30" via "10.10.3.$((10+i))"
done
ip -n r1 route add 10.10.4.0/24 via 10.10.12.2
for host in 10.10.4.2 10.10.4.6 10.10.4.10; do
  ip netns exec client ping -c 1 -W 2 "$host"
  ip netns exec lb ping -c 1 -W 2 "$host"
done
network/netem.sh "$profile" backend1
network/netem.sh status backend1
python3 -c 'import json,sys; print(json.dumps(dict(profile=sys.argv[1],anchors=sys.argv[2:])))' "$profile" "${anchors[@]}" > "$tmp/context.json"
if [[ ${1:-} == --presentation ]]; then
  # Manage Docker from the same namespace that created the anchors.
  trap - ERR
  python3 tools/benchmark/presentation.py "$tmp/context.json"
  exit
fi
# HTTP traffic originates in client. Docker commands use the launcher's mount and network context.
export SLB_CONTROL_PID=$$
export SLB_DOCKER_BIN
SLB_DOCKER_BIN=$(command -v docker)
cat > "$tmp/docker" <<'DOCKER'
#!/bin/sh
exec nsenter -t "$SLB_CONTROL_PID" -m -n "$SLB_DOCKER_BIN" "$@"
DOCKER
chmod +x "$tmp/docker"
ip netns exec client env PATH="$tmp:$PATH" python3 tools/benchmark/failure.py "$@" --backend docker --routed "$tmp/context.json"
