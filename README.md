# AOS-CX Virtual Lab

A Kubernetes-based virtual network lab that runs multiple AOS-CX switch simulators as pods and wires their ports together via REST API — no physical hardware needed. Designed to work with [Argus Network Manager](https://github.com/xod442/scoob).

---

## How it works

```
topology.yaml  ──►  Topology Controller  ──►  K8s Deployments (one pod per switch)
                            │
                            └──► REST API calls to each switch pod
                                 PATCH /interfaces/{port}
                                 { link_state: "up", neighbor: {...} }
```

1. You define switches and links in `topology.yaml`.
2. The **Topology Controller** (a K8s Job) reads the YAML and creates a Deployment + NodePort Service for each switch.
3. Once all switch pods are ready, the controller logs into each switch and PATCHes the interface state on both ends of every link — setting `link_state: "up"` and recording the neighbor.
4. Each switch is permanently reachable on `localhost:1888x` — no port-forwarding needed.

---

## Requirements

- Docker
- [kind](https://kind.sigs.k8s.io/) — `brew install kind`
- kubectl — `brew install kubectl`
- make

---

## Quick Start

```bash
make all
```

That's it. One command creates the cluster, builds images, loads them into kind, deploys everything, and wires the topology. Takes about 60 seconds.

### Step by step

```bash
make cluster   # Create kind cluster with host port mappings
make build     # Build sim + controller Docker images
make load      # Load images into kind (no registry push needed)
make apply     # Apply namespace, RBAC, and topology configmap
make run       # Run the topology controller job
make logs      # Stream controller output
```

### Watch it wire up

```
14:47:42  INFO  AOS-CX Lab Topology Controller starting
14:47:42  INFO  Topology: 4 switches, 4 links
14:47:42  INFO  Deploying switch pods...
14:47:42  INFO  Created deployment: spine-1  (NodePort 30881 -> 80)
14:47:42  INFO  Created deployment: spine-2  (NodePort 30882 -> 80)
14:47:42  INFO  Created deployment: leaf-1   (NodePort 30883 -> 80)
14:47:42  INFO  Created deployment: leaf-2   (NodePort 30884 -> 80)
14:47:49  INFO  All switches ready.
14:47:51  INFO  Wiring 4 links...
14:47:51  INFO    Wired  spine-1:1/1/1  <-->  leaf-1:1/1/49
14:47:51  INFO    Wired  spine-1:1/1/2  <-->  leaf-2:1/1/49
14:47:51  INFO    Wired  spine-2:1/1/1  <-->  leaf-1:1/1/50
14:47:51  INFO    Wired  spine-2:1/1/2  <-->  leaf-2:1/1/50
14:47:51  INFO  Topology wired. Lab is up.
```

---

## Switch Endpoints

Each switch is permanently exposed on localhost — no port-forwarding required.

| Switch  | Host      | Port  | Username | Password |
|---------|-----------|-------|----------|----------|
| spine-1 | localhost | 18881 | admin    | admin    |
| spine-2 | localhost | 18882 | admin    | admin    |
| leaf-1  | localhost | 18883 | admin    | admin    |
| leaf-2  | localhost | 18884 | admin    | admin    |

```bash
make ports   # Print this table anytime
```

### Swagger UI

```
http://localhost:18881/docs
http://localhost:18882/docs
http://localhost:18883/docs
http://localhost:18884/docs
```

---

## Using with Argus

Add each switch to [Argus Network Manager](https://github.com/xod442/scoob) using the endpoints above. From inside the Argus Docker container, use `host.docker.internal` instead of `localhost`:

| Name    | IP Address                    | Type   | User  | Pass  |
|---------|-------------------------------|--------|-------|-------|
| spine-1 | host.docker.internal:18881    | aos_cx | admin | admin |
| spine-2 | host.docker.internal:18882    | aos_cx | admin | admin |
| leaf-1  | host.docker.internal:18883    | aos_cx | admin | admin |
| leaf-2  | host.docker.internal:18884    | aos_cx | admin | admin |

Argus will poll each switch and discover:
- **System info** — hostname, platform, firmware version
- **Port status** — all 52 interfaces with link state (2 up per spine, 2 up per leaf)
- **VLANs** — VLANs 1, 10, 20, 100 pre-loaded
- **Neighbors** — each wired port knows its neighbor switch and port

---

## Topology

The default topology is a 2-spine / 2-leaf fabric. Edit `topology.yaml` to define your own.

```yaml
switches:
  - name: spine-1
    nodeport: 30881      # maps to hostPort 18881 via kind-config.yaml
  - name: leaf-1
    nodeport: 30883

links:
  - endpoints:
      - {switch: spine-1, port: "1/1/1"}
      - {switch: leaf-1,  port: "1/1/49"}
```

Each switch has ports `1/1/1` through `1/1/52` (48 copper + 4 SFP uplinks) plus `mgmt`. All ports start `link_state: "down"`. The controller sets wired ports to `"up"` and populates `neighbor` on both ends.

**To add more switches:**
1. Add entries to `topology.yaml` and `k8s/topology-configmap.yaml`
2. Add matching `extraPortMappings` to `kind-config.yaml`
3. Run `make clean && make all` to rebuild

**To rewire without rebuilding:**
1. Update `k8s/topology-configmap.yaml`
2. `kubectl apply -f k8s/topology-configmap.yaml`
3. `make run`

---

## Querying Switches Directly

```bash
# Login and get token
TOKEN=$(curl -si -X POST http://localhost:18881/rest/v10.04/login \
  -d "username=admin&password=admin" \
  | grep -i x-auth-token | awk '{print $2}' | tr -d '\r')

# System info
curl -s -H "x-auth-token: $TOKEN" \
  http://localhost:18881/rest/v10.04/system | python3 -m json.tool

# All interfaces (full detail)
curl -s -H "x-auth-token: $TOKEN" \
  "http://localhost:18881/rest/v10.04/system/interfaces?depth=2" | python3 -m json.tool

# Single interface — check wiring
curl -s -H "x-auth-token: $TOKEN" \
  http://localhost:18881/rest/v10.04/system/interfaces/1%2F1%2F1 | python3 -m json.tool

# VLANs
curl -s -H "x-auth-token: $TOKEN" \
  "http://localhost:18881/rest/v10.04/system/vlans?depth=2" | python3 -m json.tool
```

---

## Project Structure

```
aos-cx-lab/
├── sim/
│   ├── main.py            # AOS-CX switch simulator (FastAPI, 52 ports)
│   ├── Dockerfile
│   └── requirements.txt
├── controller/
│   ├── controller.py      # Reads topology.yaml, deploys pods, wires ports
│   ├── Dockerfile
│   └── requirements.txt
├── k8s/
│   ├── namespace.yaml
│   ├── controller-rbac.yaml
│   ├── topology-configmap.yaml
│   └── controller-job.yaml
├── kind-config.yaml        # Cluster config with host port mappings
├── topology.yaml           # Source of truth for lab topology
├── Makefile
└── README.md
```

---

## Teardown

```bash
make clean    # Deletes the entire kind cluster
```
