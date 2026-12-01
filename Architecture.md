# Network Architecture

This diagram shows the seven network namespaces, the two Linux bridges, and the three subnets created by `setup.sh`. Interface addresses and routes reflect `README.md` and `routing.sh`. Bridges are Layer 2 switches and have no IP addresses assigned.

```mermaid
flowchart LR
  subgraph client_subnet["Client subnet · 10.10.1.0/24"]
    direction TB
    client(["client namespace<br/>eth0 · 10.10.1.10/24<br/>default gateway · 10.10.1.1"])
    lb(["lb namespace<br/>eth0 · 10.10.1.20/24<br/>default gateway · 10.10.1.1"])
    br_client[["br-client<br/>Linux bridge · Layer 2"]]
    client --- br_client
    lb --- br_client
  end

  subgraph transit_subnet["Transit subnet · 10.10.12.0/30"]
    direction LR
    r1{{"r1 · Router 1<br/>eth0 · 10.10.1.1/24<br/>eth1 · 10.10.12.1/30<br/>route 10.10.3.0/24 via 10.10.12.2<br/>IPv4 forwarding enabled"}}
    r2{{"r2 · Router 2<br/>eth0 · 10.10.12.2/30<br/>eth1 · 10.10.3.1/24<br/>route 10.10.1.0/24 via 10.10.12.1<br/>IPv4 forwarding enabled"}}
    r1 ---|"r1 eth1 · 10.10.12.1/30 ↔ r2 eth0 · 10.10.12.2/30"| r2
  end

  subgraph backend_subnet["Backend subnet · 10.10.3.0/24"]
    direction TB
    br_backend[["br-backend<br/>Linux bridge · Layer 2"]]
    backend1(["backend1 namespace<br/>eth0 · 10.10.3.11/24<br/>default gateway · 10.10.3.1"])
    backend2(["backend2 namespace<br/>eth0 · 10.10.3.12/24<br/>default gateway · 10.10.3.1"])
    backend3(["backend3 namespace<br/>eth0 · 10.10.3.13/24<br/>default gateway · 10.10.3.1"])
    br_backend --- backend1
    br_backend --- backend2
    br_backend --- backend3
  end

  br_client ---|"r1 eth0 · 10.10.1.1/24"| r1
  r2 ---|"r2 eth1 · 10.10.3.1/24"| br_backend

  classDef endpoint fill:#EAF2F8,stroke:#2874A6,stroke-width:1.5px,color:#17202A;
  classDef bridge fill:#FCF3CF,stroke:#B7950B,stroke-width:2px,color:#17202A;
  classDef router fill:#E8F8F5,stroke:#148F77,stroke-width:2px,color:#17202A;
  class client,lb,backend1,backend2,backend3 endpoint;
  class br_client,br_backend bridge;
  class r1,r2 router;
```

## Architecture and routing path

The client and load balancer share the `10.10.1.0/24` LAN through `br-client`; traffic between them stays on that subnet. For load-balancer traffic to a backend, the load balancer sends packets to its default gateway, Router 1 (`10.10.1.1`). Router 1 forwards them over the transit link to Router 2 (`10.10.12.2`), which delivers them to the backend subnet through `br-backend`. Replies use Router 2 as the backend gateway and follow Router 2's route to `10.10.1.0/24` via Router 1 (`10.10.12.1`). Both routers have IPv4 forwarding enabled.

## HTTP endpoints and flows

| Mode | Frontend | Upstream services |
|---|---|---|
| Manual routed Python | 10.10.1.20:8080 | 10.10.3.11:9001, 10.10.3.12:9002, 10.10.3.13:9003 |
| Routed Docker presentation | 10.10.1.20:8080 | 10.10.4.2:80, 10.10.4.6:80, 10.10.4.10:80 |
| Local comparison | 127.0.0.1:8080 (Python), 127.0.0.1:8081 (HAProxy) | 127.0.0.1 ports 9001, 9002, 9003 |

Docker extends each backend namespace with a /30. The three subnets are 10.10.4.0/30, 10.10.4.4/30 and 10.10.4.8/30. The namespaces use .1, .5 and .9 as the respective gateways. R2 routes each subnet via its corresponding backend namespace. R1 reaches the Docker subnet range via R2.

A client GET / reaches the proxy over one TCP connection. The proxy opens an upstream connection through both routers to the selected backend. Nginx receives it on port 80 and forwards it to the Python handler on container loopback port 8000. The backend identity returns in the HTTP body. Independent GET /health probes originate at the proxy. Three consecutive failures remove a service and one success restores it. Replies from the two surviving services continue through the same frontend.

[Client capture](client-http.pcapng) · [Client screenshot](client-http.png) · [Router capture](routed-http.pcapng) · [Router screenshot](routed-http.png) · [Setup and reproduction](README.md)
