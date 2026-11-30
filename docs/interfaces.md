# Interfaces (team contract)

Project: CS3001 Project 5, Software Load Balancer with Health Checks.
Everyone builds against this page. If you need to change something here, tell the team first.

## 1. Backends (Aazan: Docker backends)

| Item | Value |
|---|---|
| Ports | 9001, 9002, 9003 |
| `GET /` | `200`, body `Hello from <name>` |
| `GET /health` | `200`, body `OK` |
| Delay | env var `DELAY_MS` adds artificial latency to `GET /` only (not to `/health`) |
| Unequal capacity | e.g. 0 ms / 100 ms / 500 ms |
| Connection handling | **Must close the connection after every response** (`Connection: close`). For Nginx set `keepalive_timeout 0;`. The proxy reads the backend response until the backend closes. |

A local stand-in is `tools/dev_backend.py` (env vars `BIND_HOST` (default `127.0.0.1`), `PORT`, `NAME`, `DELAY_MS`).

## 2. Load balancer (Mushaf: LB core)

Start: `python3 src/proxy.py --algo roundrobin|leastconn|iphash|dynamic [--config config.yaml]`

`config.yaml`:

```yaml
listen: {host: 127.0.0.1, port: 8080}   # in the routed topology use 0.0.0.0 or the LB's own IP
backends:
  - {host: 127.0.0.1, port: 9001}
  - {host: 127.0.0.1, port: 9002}
  - {host: 127.0.0.1, port: 9003}
health:
  interval_s: 1        # seconds between checks, per backend
  fail_threshold: 3    # consecutive failures before DOWN
  timeout_s: 1         # per-check timeout (optional, default 1)
```

Behaviour:
- Health check: `GET /health` on each backend every `interval_s`. DOWN after `fail_threshold` consecutive failures (connect error, timeout, or non-200). UP again after 1 successful check.
- No healthy backend: `503 Service Unavailable`. Chosen backend unreachable: `502 Bad Gateway`.
- Health transitions are logged as `[HH:MM:SS.mmm] [health] <host:port> is DOWN|UP`. Use these timestamps to compute failure detection time.
- The proxy supports client keep-alive and request bodies with Content-Length. Chunked request bodies return 501. In the finalization working copy, a stalled request body returns 408 and an incomplete declared upstream response returns 502.

## 3. HAProxy reference (Aazan)

Listen on port 8081 alongside the Python proxy on port 8080, with the same backends, equivalent settings so the comparison is fair:

- `balance roundrobin` / `leastconn` / `source` (client-IP hash)
- `option httpchk GET /health`
- `server <name> <ip>:<port> check inter 1s fall 3 rise 1`
- `timeout check 1s`

(Aazan to verify exact syntax against the HAProxy version used.)

## 4. Topology and addressing (Abbas)

The client (10.10.1.10) and LB (10.10.1.20) share the client LAN.
The LB reaches the backend LAN through r1 and r2 over 10.10.12.0/30.
The manual demo runs HTTP directly on 10.10.3.11:9001, 10.10.3.12:9002 and 10.10.3.13:9003.
The Docker benchmark extends these nodes with links to containers at 10.10.4.2:80, 10.10.4.6:80 and 10.10.4.10:80.

[Addressing diagram](../network/topology.md) · [Network scripts and capture points](../network/README.md) · [Manual demo](../README.md#presenter-walkthrough)

## 5. Experiment plan (shared)

- Concurrency: 50 / 200 / 500 connections, 60 s each, one backend killed at t = 30 s.
- Metrics: req/s, p50/p95/p99 latency, requests per backend, failure detection time, failed requests during failure, LB CPU.
- Each metric under 3 network conditions x 3 runs (mean and standard deviation).

## 6. Who does what

| Person | Owns |
|---|---|
| Mushaf | LB core (proxy, 3 algorithms, health checks, optional dynamic weights), design/analysis report sections |
| Abbas | Routed topology (2+ routers, 3+ subnets), tc netem, pcaps, architecture diagram, addressing plan |
| Aazan | Docker backends, HAProxy config, load tests, plots |
| Everyone | Report sections, README, AI-use disclosure |
