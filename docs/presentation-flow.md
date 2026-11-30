# From one command to a recovered backend

`sudo ./tools/benchmark/routed.sh normal --presentation`

Read the first chart from top to bottom. The second opens the **six client requests** step and follows one request. Reply counts below are the checks built into the command, in backend1 / backend2 / backend3 order.

## Command flow

```mermaid
flowchart TD
  subgraph host["Host · routed.sh"]
    A["Check profile and root access"] --> B["Build Aazan's Nginx + Python image"]
    B --> C["Start a private network and mount namespace"]
  end
  subgraph lab["Private lab · routed.sh"]
    subgraph network["Abbas · network setup"]
      D["setup.sh: create client, lb, r1, r2 and three backend nodes"] --> E["routing.sh: set gateways, routes and router forwarding"]
      E --> F["verify.sh: check addresses, links, routes and pings"]
    end
    subgraph wiring["Connect Docker to the routed network"]
      G["For each backend, start a network-holder container"] --> H["Connect its backend node to the holder with a private /30 link"]
      H --> I["Install routes and ping all three endpoints from client and lb"]
      I --> J["normal: clear any launcher-managed impairment on backend1 and show status"]
      J --> K["Save holder IDs and profile in temporary context"]
    end
    F --> G
    K --> L{"Presentation flag?"}
    L -->|Yes| M["Run presentation.py from the lab's control namespace"]
    L -->|No| ALT["Separate HAProxy failure benchmark via failure.py"]
    subgraph services["Aazan's backends and Mushaf's proxy"]
      N["Start three Docker apps sharing the holders' networks; delays 0 / 100 / 500 ms"] --> O["From lb, wait for OK from each /health endpoint"]
      O --> P["Write temporary config using Docker IPs and port 80"]
      P --> Q["Start proxy.py in lb on 10.10.1.20:8080 with round robin"]
    end
    M --> N
    subgraph exercise["presentation.py · exercise and check recovery"]
      R["From client, send six GET requests; expect 2 / 2 / 2"] --> S["Stop backend2's app; its network holder stays up"]
      S --> T["Wait for the proxy to log DOWN after three failed probes"]
      T --> U["Send six requests; expect 3 / 0 / 3"]
      U --> V["Restart backend2's app at the same address"]
      V --> W["Wait for the proxy to log UP after one successful probe"]
      W --> X["Send six requests; expect 2 / 2 / 2"]
    end
    Q --> R
  end
  C --> D
  X --> Y["Stop proxy, remove apps, temporary config and log"]
  Y --> Z["Remove holder containers and context; leave private lab and remove temporary image"]
```

The proxy checks each backend in the background throughout the exercise. The launcher waits for the health transition before sending the next batch. Those six requests establish distribution **after** detection or recovery. They do not measure the number of errors during the transition. A failed command, expired wait, or unexpected count makes the presentation exit with an error; registered cleanup handlers release the resources created by that stage.

## Inside one client request

```mermaid
flowchart TD
  subgraph frontend["First TCP connection · client LAN"]
    C["client 10.10.1.10 sends GET /"] --> BR["br-client"] --> LB["Python proxy 10.10.1.20:8080"]
  end
  LB --> PICK{"Next healthy backend in round-robin order?"}
  PICK -->|None| ERR["Return HTTP 503 to client"]
  subgraph upstream["Second TCP connection · routed by Abbas's network"]
    R1["r1 receives traffic through br-client"] --> R2["r2 across transit link 10.10.12.0/30"] --> BB["br-backend"]
    BB --> N["Selected backend namespace on 10.10.3.0/24"]
    N --> APP["Docker Nginx on port 80: 10.10.4.2, 10.10.4.6 or 10.10.4.10"]
  end
  PICK -->|Selected| R1
  APP --> PY["Nginx forwards to its Python app on 127.0.0.1:8000"]
  PY --> BODY["GET / waits for the configured delay and returns Hello from backendN"]
  BODY --> BACK["Nginx sends response back through r2 and r1 to the proxy"]
  BACK --> DONE["Proxy returns the response on the client connection"]
```

| If the instructor asks | Where to point |
|---|---|
| Who chooses the backend? | Mushaf's [round-robin selection and health watcher](../src/proxy.py). The routers deliver packets to the chosen address. |
| Why can a stopped backend still have an IP? | Aazan's [launcher](../tools/benchmark/routed.sh) gives each app a separate network-holder container. The presentation stops the app while its link and routes stay available. |
| Which address is the HTTP service? | Backend nodes are 10.10.3.11, .12 and .13. Their Docker services are **10.10.4.2:80**, **10.10.4.6:80** and **10.10.4.10:80**. [Topology](../network/topology.md) |
| Where is the evidence checked? | The [presentation driver](../tools/benchmark/presentation.py) checks health responses, reads the proxy's DOWN/UP log and counts the backend names in each batch of six replies. |
