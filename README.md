# AOS-CX Virtual Lab

A Docker-based virtual network lab that runs multiple AOS-CX switch simulators and wires their ports together via REST API — no physical hardware, no Kubernetes, no cloud account needed. Spin up four switches on your laptop in under a minute.

Designed to work with [Argus Network Manager](https://github.com/xod442/scoob).

**[Student Lab Guide →](labs/lab-guide.md)** — hands-on labs covering CLI navigation, VLANs, static routing, BGP, OSPF, and more.

---

## How it works

```
topology.yaml  ──►  controller container  ──►  REST API calls to each switch
                                                PATCH /interfaces/{port}
                                                { link_state: "up", neighbor: {...} }
```

1. You define switches and links in `topology.yaml`.
2. `docker compose up` starts one container per switch plus a one-shot **controller** container.
3. The controller waits for all switches to pass their healthchecks, then logs into each switch and PATCHes both ends of every link — setting `link_state: "up"` and recording the neighbor.
4. Each switch is reachable on `localhost:1888x` (REST) and `localhost:2288x` (SSH).

---

## Requirements

- **Docker Desktop** (or Docker Engine + Compose plugin)
- **make**

That's it. No kind, no kubectl, no Kubernetes.

---

## Quick Start

```bash
git clone https://github.com/xod442/aos-cx-lab
cd aos-cx-lab

# Generate a persistent SSH host key (one time)
mkdir -p keys
ssh-keygen -t rsa -b 2048 -f keys/ssh_host_rsa_key -N ""

make all
```

One command builds the images, starts all containers, waits for the topology to wire, and prints the controller log. Takes about 60 seconds.

### Step by step

```bash
make build   # Build sim + controller Docker images
make up      # Start containers and wire topology
make logs    # Stream live logs from all containers
make down    # Stop containers (keeps images)
make clean   # Stop containers and remove images
make reset   # Wipe switch state and re-wire (no rebuild)
make ports   # Print the switch access table
```

### What you'll see

```
15:27:40  INFO      AOS-CX Lab Topology Controller starting
15:27:40  INFO      Topology: 4 switches, 4 links
15:27:40  INFO      Waiting up to 60s for 4 switches...
15:27:41  INFO        [ready] aos-cx-1
15:27:41  INFO        [ready] aos-cx-2
15:27:41  INFO        [ready] aos-cx-3
15:27:41  INFO        [ready] aos-cx-4
15:27:41  INFO      All switches ready.
15:27:42  INFO      Wiring 4 links...
15:27:42  INFO        Wired  aos-cx-1:1/1/1  <-->  aos-cx-3:1/1/49
15:27:42  INFO        Wired  aos-cx-1:1/1/2  <-->  aos-cx-4:1/1/49
15:27:42  INFO        Wired  aos-cx-2:1/1/1  <-->  aos-cx-3:1/1/50
15:27:42  INFO        Wired  aos-cx-2:1/1/2  <-->  aos-cx-4:1/1/50
15:27:42  INFO      Topology wired. Lab is up.
```

---

## Switch Endpoints

Each switch is exposed on localhost — no port-forwarding required.

| Switch  | REST API               | SSH CLI                            | User  | Pass  |
|---------|------------------------|------------------------------------|-------|-------|
| aos-cx-1 | http://localhost:18881 | `ssh admin@localhost -p 22881`     | admin | admin |
| aos-cx-2 | http://localhost:18882 | `ssh admin@localhost -p 22882`     | admin | admin |
| aos-cx-3  | http://localhost:18883 | `ssh admin@localhost -p 22883`     | admin | admin |
| aos-cx-4  | http://localhost:18884 | `ssh admin@localhost -p 22884`     | admin | admin |

```bash
make ports   # Print this table anytime
```

---

## SSH CLI (Hands-on Practice)

Each switch runs a full interactive AOS-CX CLI over SSH:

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
show interface counters [<name> | detail | errors]
show vlan [<id>]
show lldp neighbors
show running-config
show log
show ip interface
show ip route
show bgp summary
show bgp neighbors [<ip>]
show ospf neighbor
show ospf interface
show ospf database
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
router ospf <process-id>
no router ospf
end / exit
```

**Interface config mode** (`switch(config-if)#`)

```
description <text>
shutdown / no shutdown
mtu <bytes>
vlan access <id>
ip address <addr>/<prefix-len>
no ip address
routing / no routing
ip ospf area <area-id>
ip ospf cost <cost>
exit
```

**BGP config mode** (`switch(config-router)#`)

```
bgp router-id <ip>
neighbor <ip> remote-as <asn>
no neighbor <ip>
network <prefix/len>
no network <prefix/len>
end / exit
```

**OSPF config mode** (`switch(config-ospf)#`)

```
router-id <ip>
passive-interface <port>
redistribute connected
end / exit
```

Type `?` at any prompt for context-sensitive help.

### Persistent SSH host key

The SSH host key lives in `keys/ssh_host_rsa_key` (gitignored, generated once with `ssh-keygen`). It's bind-mounted read-only into every switch container so the fingerprint never changes across `make reset` or `make all` rebuilds.

If you see a host key warning after a fresh setup, clear the old entries once:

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
| aos-cx-1 | host.docker.internal:18881     | aos_cx | admin | admin |
| aos-cx-2 | host.docker.internal:18882     | aos_cx | admin | admin |
| aos-cx-3  | host.docker.internal:18883     | aos_cx | admin | admin |
| aos-cx-4  | host.docker.internal:18884     | aos_cx | admin | admin |

Argus will poll each switch and discover:
- **System info** — hostname, platform, firmware version
- **Port status** — all 52 interfaces with link state (2 up per switch)
- **VLANs** — VLANs 1, 10, 20, 100 pre-loaded
- **Neighbors** — each wired port knows its neighbor switch and port

---

## Topology

The default topology is a fabric of four AOS-CX switches — aos-cx-1 and aos-cx-2 uplinked to aos-cx-3 and aos-cx-4:

```
        aos-cx-1          aos-cx-2
        1/1/1  1/1/2    1/1/1  1/1/2
          |      |        |      |
       1/1/49  1/1/49  1/1/50  1/1/50
        aos-cx-3              aos-cx-4
```

Edit `topology.yaml` to define your own:

```yaml
switches:
  - name: aos-cx-1
  - name: aos-cx-2
  - name: aos-cx-3
  - name: aos-cx-4

links:
  - endpoints:
      - {switch: aos-cx-1, port: "1/1/1"}
      - {switch: aos-cx-3,  port: "1/1/49"}
```

Each switch has ports `1/1/1` through `1/1/52` plus `mgmt`. All ports start `link_state: "down"`. The controller sets wired ports to `"up"` and populates `neighbor` on both ends.

**To add more switches:**
1. Add the switch to `topology.yaml`
2. Add a new service in `docker-compose.yaml` (copy an existing switch block, increment ports)
3. Run `make clean && make all`

**To rewire without rebuilding:**
1. Update `topology.yaml`
2. `make reset`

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
│   ├── controller.py           # Reads topology.yaml, waits for switches, wires ports
│   ├── Dockerfile
│   └── requirements.txt
├── labs/
│   └── lab-guide.md            # Student lab guide
├── keys/
│   └── ssh_host_rsa_key        # Persistent SSH host key (gitignored, generate once)
├── docker-compose.yaml         # All services: aos-cx-1, aos-cx-2, aos-cx-3, aos-cx-4, controller
├── topology.yaml               # Source of truth for lab topology
├── Makefile
└── README.md
```

---

## Teardown

```bash
make down    # Stop containers, keep images (fast restart with make up)
make clean   # Stop containers and remove images
```

To rebuild from scratch:

```bash
make clean && make all
```
