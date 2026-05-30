# AOS-CX Virtual Lab

A Kubernetes-based virtual network lab that runs multiple AOS-CX switch simulators as pods and wires their ports together via REST API calls — no physical hardware needed.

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
2. The **Topology Controller** (a K8s Job) reads the YAML and creates a Deployment + Service for each switch.
3. Once all switch pods are ready, the controller logs into each switch and PATCHes the interface state on both ends of every link — setting `link_state: "up"` and recording the neighbor.
4. You can then query any switch's REST API to inspect the topology as if it were real hardware.

---

## Requirements

- Docker
- [kind](https://kind.sigs.k8s.io/) — `brew install kind`
- kubectl — `brew install kubectl`
- make

---

## Quick Start

### 1. Create the kind cluster

```bash
make cluster
```

### 2. Build images and load into kind

```bash
make build load
```

> `kind load docker-image` copies images directly into the cluster — no Docker Hub push needed.

### 3. Deploy RBAC and configmap

```bash
make apply
```

### 4. Run the topology controller

```bash
make run
```

### 5. Watch the controller wire everything up

```bash
make logs
```

You'll see output like:

```
09:12:01  INFO     AOS-CX Lab Topology Controller starting
09:12:01  INFO     Topology: 4 switches, 4 links
09:12:01  INFO     Deploying switch pods...
09:12:03  INFO     Created deployment: spine-1
09:12:03  INFO     Created deployment: spine-2
09:12:03  INFO     Created deployment: leaf-1
09:12:03  INFO     Created deployment: leaf-2
09:12:15  INFO       [ready] spine-1
09:12:17  INFO       [ready] leaf-1
09:12:18  INFO       [ready] spine-2
09:12:19  INFO       [ready] leaf-2
09:12:19  INFO     All switches ready.
09:12:19  INFO     Wiring 4 links...
09:12:19  INFO       Wired  spine-1:1/1/1  <-->  leaf-1:1/1/49
09:12:19  INFO       Wired  spine-1:1/1/2  <-->  leaf-2:1/1/49
09:12:20  INFO       Wired  spine-2:1/1/1  <-->  leaf-1:1/1/50
09:12:20  INFO       Wired  spine-2:1/1/2  <-->  leaf-2:1/1/50
09:12:20  INFO     Topology wired. Lab is up.
```

---

## Topology

Edit `topology.yaml` (and mirror it in `k8s/topology-configmap.yaml`) to define your lab.

```yaml
switches:
  - name: spine-1
  - name: spine-2
  - name: leaf-1
  - name: leaf-2

links:
  - endpoints:
      - {switch: spine-1, port: "1/1/1"}
      - {switch: leaf-1,  port: "1/1/49"}
  # ... more links
```

Each switch gets ports `1/1/1` through `1/1/48` plus `mgmt`. All ports start with `link_state: "down"`. The controller sets them `"up"` and populates `neighbor` on both ends of every defined link.

---

## Querying Switches

Port-forward a switch to your laptop:

```bash
kubectl port-forward -n aos-cx-lab svc/spine-1 8881:80 &
kubectl port-forward -n aos-cx-lab svc/leaf-1  8882:80 &
```

Then use the REST API:

```bash
# Login
TOKEN=$(curl -si -X POST http://localhost:8881/rest/v10.04/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"admin"}' \
  | grep x-auth-token | awk '{print $2}' | tr -d '\r')

# Check interface 1/1/1 — should show link_state: up and neighbor: leaf-1
curl -s -H "x-auth-token: $TOKEN" \
  http://localhost:8881/rest/v10.04/system/interfaces/1%2F1%2F1 | python3 -m json.tool

# Swagger UI
open http://localhost:8881/docs
```

---

## Customizing the Topology

To rewire the lab after changing `topology.yaml`:

1. Update `k8s/topology-configmap.yaml` to match your new `topology.yaml`.
2. Reapply the configmap: `kubectl apply -f k8s/topology-configmap.yaml`
3. Re-run the controller: `make run`

The controller will update existing deployments and rewire all links.

---

## Project Structure

```
aos-cx-lab/
├── sim/
│   ├── main.py            # AOS-CX switch simulator (FastAPI)
│   ├── Dockerfile
│   └── requirements.txt
├── controller/
│   ├── controller.py      # Topology controller — deploys pods and wires ports
│   ├── Dockerfile
│   └── requirements.txt
├── k8s/
│   ├── namespace.yaml
│   ├── controller-rbac.yaml
│   ├── topology-configmap.yaml
│   └── controller-job.yaml
├── topology.yaml           # Source of truth for your lab topology
├── Makefile
└── README.md
```

---

## Teardown

```bash
make clean    # deletes the entire kind cluster
```
