# AOS-CX Virtual Lab

A Kubernetes-based virtual network lab that runs multiple AOS-CX switch simulators as pods and wires their ports together via REST API — no physical hardware needed. Designed to work with [Argus Network Manager](https://github.com/xod442/scoob).

**[Student Lab Guide →](labs/lab-guide.md)** — four hands-on labs covering CLI navigation, VLANs, static routing, and BGP.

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
4. Each switch is permanently reachable on `localhost:1888x` (REST) and `localhost:2288x` (SSH) — no port-forwarding needed.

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

One command creates the cluster, builds images, loads them into kind, deploys everything, and wires the topology. Takes about 60 seconds.

### Step by step

```bash
make cluster   # Create kind cluster with host port mappings
make build     # Build sim + controller Docker images
make load      # Load images into kind (no registry push needed)
make apply     # Apply namespace, RBAC, configmap, and SSH host key secret
make run       # Run the topology controller job
make logs      # Stream controller output
```

### Watch it wire up

```
17:08:31  INFO  AOS-CX Lab Topology Controller starting
17:08:31  INFO  Topology: 4 switches, 4 links
17:08:31  INFO  Deploying switch pods...
17:08:31  INFO  Created service: spine-1  (REST:30881 SSH:31881)
17:08:31  INFO  Created service: spine-2  (REST:30882 SSH:31882)
17:08:31  INFO  Created service: leaf-1   (REST:30883 SSH:31883)
17:08:31  INFO  Created service: leaf-2   (REST:30884 SSH:31884)
17:08:40  INFO  All switches ready.
17:08:42  INFO  Wiring 4 links...
17:08:42  INFO    Wired  spine-1:1/1/1  <-->  leaf-1:1/1/49
17:08:42  INFO    Wired  spine-1:1/1/2  <-->  leaf-2:1/1/49
17:08:42  INFO    Wired  spine-2:1/1/1  <-->  leaf-1:1/1/50
17:08:42  INFO    Wired  spine-2:1/1/2  <-->  leaf-2:1/1/50
17:08:42  INFO  Topology wired. Lab is up.
```

---

## Switch Endpoints

Each switch is permanently exposed on localhost — no port-forwarding required.

| Switch  | REST API              | SSH CLI                            | User  | Pass  |
|---------|-----------------------|------------------------------------|-------|-------|
| spine-1 | http://localhost:18881 | `ssh admin@localhost -p 22881`    | admin | admin |
| spine-2 | http://localhost:18882 | `ssh admin@localhost -p 22882`    | admin | admin |
| leaf-1  | http://localhost:18883 | `ssh admin@localhost -p 22883`    | admin | admin |
| leaf-2  | http://localhost:18884 | `ssh admin@localhost -p 22884`    | admin | admin |

```bash
make ports   # Print this table anytime
```

---

## SSH CLI (Hands-on Practice)

Each switch runs a full interactive AOS-CX CLI over SSH. Connect with:

```bash
ssh admin@localhost -p 22881
# Password: admin
```

### Available commands

**EXEC mode** (`switch#`)

```
show version
show system
show interfaces [brief | <name>]
show vlan [<id>]
show lldp neighbors
show running-config
show log
show ip interface
show ip route
show bgp summary
show bgp neighbors [<ip>]
ping <host>
traceroute <host>
write memory
copy running-config startup-config
configure terminal
exit
```

**CONFIG mode** (`switch(config)#`)

```
hostname <name>
vlan <id>
interface <name>
ip route <prefix/len> <next-hop>
no ip route <prefix/len> <next-hop>
router bgp <asn>
no router bgp
end
exit
```

**VLAN config mode** (`switch(config-vlan-N)#`)

```
name <vlan-name>
exit
```

**Interface config mode** (`switch(config-if)#`)

```
description <text>
shutdown
no shutdown
mtu <bytes>
vlan access <id>
ip address <addr>/<prefix-len>
no ip address
routing
no routing
exit
```

**BGP config mode** (`switch(config-router)#`)

```
bgp router-id <ip>
neighbor <ip> remote-as <asn>
no neighbor <ip>
network <prefix/len>
no network <prefix/len>
end
exit
```

Type `?` at any prompt for context-sensitive help.

### Routing and BGP walkthrough

Configure an IP address, static route, and BGP session on `spine-1`:

```
spine-1# configure terminal
spine-1(config)# interface 1/1/1
spine-1(config-if)# ip address 10.0.1.1/30
spine-1(config-if)# exit

spine-1(config)# ip route 0.0.0.0/0 10.0.1.2

spine-1(config)# router bgp 65001
spine-1(config-router)# bgp router-id 10.0.1.1
spine-1(config-router)# neighbor 10.0.1.2 remote-as 65002
spine-1(config-router)# network 10.0.1.0/30
spine-1(config-router)# end

spine-1# show ip route

Codes: K - kernel, C - connected, S - static, B - BGP

K    0.0.0.0/0 [0/0]
C    10.0.1.0/30 is directly connected, 1/1/1
S    0.0.0.0/0 via 10.0.1.2 [1/0]

spine-1# show bgp summary

BGP router identifier 10.0.1.1, local AS number 65001

Neighbor         AS         MsgRcvd    MsgSent    Up/Down      State/PfxRcd
------------------------------------------------------------------------
10.0.1.2         65002      151        151        00:02:34     Established (4)
```

### LLDP neighbors

The wired links are reflected in LLDP. From `spine-1`:

```
spine-1# show lldp neighbors

Local Port       Neighbor             Remote Port      Capabilities
------------------------------------------------------------------------
1/1/1            leaf-1               1/1/49           B, R
1/1/2            leaf-2               1/1/49           B, R
```

From `leaf-1`:

```
leaf-1# show lldp neighbors

Local Port       Neighbor             Remote Port      Capabilities
------------------------------------------------------------------------
1/1/49           spine-1              1/1/1            B, R
1/1/50           spine-2              1/1/1            B, R
```

### Persistent SSH host key

The SSH host key is stored in a Kubernetes Secret (`k8s/ssh-host-key-secret.yaml`) and mounted into every pod. The fingerprint never changes across rebuilds:

```
SHA256:Eb+iiSpJy0idSmEc39VHaD7E8EqeeGMDA72c0RAHpEM
```

If you do see a host key warning after a fresh `make all`, clear the old entries once:

```bash
ssh-keygen -R '[localhost]:22881'
ssh-keygen -R '[localhost]:22882'
ssh-keygen -R '[localhost]:22883'
ssh-keygen -R '[localhost]:22884'
```

---

## REST API

Each switch exposes AOS-CX REST API v10.04. Browse the Swagger UI:

```
http://localhost:18881/docs
```

### Example queries

```bash
# Login and capture token
TOKEN=$(curl -si -X POST http://localhost:18881/rest/v10.04/login \
  -d "username=admin&password=admin" \
  | grep -i x-auth-token | awk '{print $2}' | tr -d '\r')

# System info
curl -s -H "x-auth-token: $TOKEN" \
  http://localhost:18881/rest/v10.04/system | python3 -m json.tool

# All interfaces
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

## Using with Argus

Add each switch to [Argus Network Manager](https://github.com/xod442/scoob) using the endpoints below. From inside the Argus Docker container, use `host.docker.internal` instead of `localhost`:

| Name    | IP Address                     | Type   | User  | Pass  |
|---------|--------------------------------|--------|-------|-------|
| spine-1 | host.docker.internal:18881     | aos_cx | admin | admin |
| spine-2 | host.docker.internal:18882     | aos_cx | admin | admin |
| leaf-1  | host.docker.internal:18883     | aos_cx | admin | admin |
| leaf-2  | host.docker.internal:18884     | aos_cx | admin | admin |

Argus will poll each switch and discover:
- **System info** — hostname, platform, firmware version
- **Port status** — all 52 interfaces with link state (2 up per spine, 2 up per leaf)
- **VLANs** — VLANs 1, 10, 20, 100 pre-loaded
- **Neighbors** — each wired port knows its neighbor switch and port

---

## Topology

The default topology is a 2-spine / 2-leaf fabric:

```
        spine-1          spine-2
        1/1/1  1/1/2    1/1/1  1/1/2
          |      |        |      |
       1/1/49  1/1/49  1/1/50  1/1/50
        leaf-1              leaf-2
```

Edit `topology.yaml` (and `k8s/topology-configmap.yaml`) to define your own:

```yaml
switches:
  - name: spine-1
    nodeport: 30881        # maps to hostPort 18881 via kind-config.yaml
    ssh_nodeport: 31881    # maps to hostPort 22881

links:
  - endpoints:
      - {switch: spine-1, port: "1/1/1"}
      - {switch: leaf-1,  port: "1/1/49"}
```

Each switch has ports `1/1/1` through `1/1/52` plus `mgmt`. All ports start `link_state: "down"`. The controller sets wired ports to `"up"` and populates `neighbor` on both ends.

**To add more switches:**
1. Add entries to `topology.yaml` and `k8s/topology-configmap.yaml`
2. Add matching `extraPortMappings` to `kind-config.yaml`
3. Run `make clean && make all` to rebuild

**To rewire without rebuilding:**
1. Update `k8s/topology-configmap.yaml`
2. `kubectl apply -f k8s/topology-configmap.yaml`
3. `make run`

---

## Project Structure

```
aos-cx-lab/
├── sim/
│   ├── main.py                 # AOS-CX REST API simulator (FastAPI, 52 ports)
│   ├── ssh_server.py           # AOS-CX interactive SSH CLI (asyncssh)
│   ├── Dockerfile
│   └── requirements.txt
├── controller/
│   ├── controller.py           # Reads topology, deploys pods, wires ports
│   ├── Dockerfile
│   └── requirements.txt
├── k8s/
│   ├── namespace.yaml
│   ├── controller-rbac.yaml
│   ├── controller-job.yaml
│   ├── topology-configmap.yaml
│   └── ssh-host-key-secret.yaml  # Persistent SSH host key
├── kind-config.yaml            # Cluster config with host port mappings
├── topology.yaml               # Source of truth for lab topology
├── Makefile
└── README.md
```

---

## Teardown

```bash
make clean    # Deletes the entire kind cluster
```

To rebuild from scratch:

```bash
make clean && make all
```
