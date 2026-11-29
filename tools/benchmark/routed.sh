#!/usr/bin/env bash
# Start a disposable copy of the team topology. Docker stays on the host.
set -euo pipefail
case "${1:-}" in normal|delay|bandwidth) profile=$1; shift;; *) echo 'Usage: sudo routed.sh normal|delay|bandwidth [failure.py options]' >&2; exit 2;; esac
if [[ $EUID != 0 ]]; then echo 'This launcher requires root, Docker and iproute2.' >&2; exit 1; fi
# A private network and mount namespace prevents collisions with teammates' labs.
if [[ ${SLB_ROUTED_INNER:-} != "$$" ]]; then
  # Build before isolation: Docker BuildKit authenticates using host DNS.
  SLB_IMAGE="slb-routed-$(cat /proc/sys/kernel/random/uuid)"
  export SLB_IMAGE
  project=$(cd "$(dirname "$0")/../.." && pwd)
  docker build -t "$SLB_IMAGE" -f "$project/backends/nginx/dockerfile" "$project/backends/nginx"
  trap 'docker image rm "$SLB_IMAGE" >/dev/null' EXIT
  unshare --net --mount --propagation private bash -c 'export SLB_ROUTED_INNER=$$; exec "$@"' bash "$0" "$profile" "$@"
  exit
fi
cd "$(dirname "$0")/../.."
mkdir -p /run/netns
mount -t tmpfs tmpfs /run/netns
docker info >/dev/null
network/setup.sh
network/routing.sh
network/verify.sh
tmp=$(mktemp -d)
anchors=()
cleanup() {
  for id in "${anchors[@]}"; do docker rm -f "$id" >/dev/null || true; done
  rm -f "$tmp/context.json"
  rmdir "$tmp"
}
trap cleanup EXIT
# Containers share a persistent network namespace so killing the app leaves
# routes and tc settings intact. Each backend namespace forwards one /30.
for i in 1 2 3; do
  ns=backend$i
  base=$((4*(i-1)))
  id=$(docker run --network none -d "$SLB_IMAGE" sleep infinity)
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
ip netns exec client python3 tools/benchmark/failure.py "$@" --backend docker --routed "$tmp/context.json"
