# AOS-CX Virtual Lab Guide

## Overview

This guide walks through four hands-on labs using a virtual 2-spine / 2-leaf network fabric. Each switch runs a full AOS-CX CLI over SSH. No physical hardware is required.

### Lab Topology

```
        spine-1 (AS 65001)        spine-2 (AS 65002)
          1/1/1    1/1/2          1/1/1    1/1/2
            |        |              |        |
         1/1/49   1/1/49         1/1/50   1/1/50
           leaf-1 (AS 65101)       leaf-2 (AS 65102)
```

### Switch Access

| Switch  | SSH                               | REST API               | Credentials   |
|---------|-----------------------------------|------------------------|---------------|
| spine-1 | `ssh admin@localhost -p 22881`    | http://localhost:18881 | admin / admin |
| spine-2 | `ssh admin@localhost -p 22882`    | http://localhost:18882 | admin / admin |
| leaf-1  | `ssh admin@localhost -p 22883`    | http://localhost:18883 | admin / admin |
| leaf-2  | `ssh admin@localhost -p 22884`    | http://localhost:18884 | admin / admin |

> **Tip:** Open four terminal windows — one per switch — and keep them open throughout the labs.

---

## Lab 1 — CLI Navigation and Topology Discovery

**Objective:** Get comfortable with AOS-CX CLI modes, understand the lab topology by exploring what the switches already know about their neighbors.

**Time:** ~20 minutes

---

### 1.1 Connect to spine-1

```bash
ssh admin@localhost -p 22881
# Password: admin
```

You land at the EXEC prompt:

```
spine-1#
```

### 1.2 Explore CLI modes

AOS-CX has three main CLI modes. Practice moving between them:

```
spine-1# configure terminal
spine-1(config)# interface 1/1/1
spine-1(config-if)# exit
spine-1(config)# end
spine-1#
```

| Mode | Prompt | Purpose |
|------|--------|---------|
| EXEC | `switch#` | Monitoring and show commands |
| CONFIG | `switch(config)#` | Global configuration |
| Interface | `switch(config-if)#` | Per-interface configuration |

Type `?` at any prompt to see available commands:

```
spine-1# ?
spine-1(config)# ?
spine-1(config-if)# ?
```

### 1.3 Check software version and system status

```
spine-1# show version
spine-1# show system
```

Note the platform name, OS version, and uptime.

### 1.4 Explore the interfaces

```
spine-1# show interfaces brief
```

You should see 52 data ports plus `mgmt`. Most ports show `link_state: down`. Find the two ports that are **up** — these are the wired uplinks to the leaf switches.

Now look at one of those ports in detail:

```
spine-1# show interfaces 1/1/1
```

### 1.5 Discover the topology with LLDP

```
spine-1# show lldp neighbors
```

**Expected output:**

```
Local Port       Neighbor             Remote Port      Capabilities
------------------------------------------------------------------------
1/1/1            leaf-1               1/1/49           B, R
1/1/2            leaf-2               1/1/49           B, R
```

Now connect to `leaf-1` in a second terminal and run the same command:

```bash
ssh admin@localhost -p 22883
```

```
leaf-1# show lldp neighbors
```

**Expected output:**

```
Local Port       Neighbor             Remote Port      Capabilities
------------------------------------------------------------------------
1/1/49           spine-1              1/1/1            B, R
1/1/50           spine-2              1/1/1            B, R
```

### 1.6 Check the pre-loaded VLANs

```
spine-1# show vlan
```

Four VLANs are pre-configured on every switch:

| ID  | Name         | Purpose         |
|-----|--------------|-----------------|
| 1   | DEFAULT_VLAN_1 | Default VLAN  |
| 10  | MGMT         | Management      |
| 20  | DATA         | User data       |
| 100 | SERVERS      | Server segment  |

### 1.7 View the running configuration

```
spine-1# show running-config
```

Notice the configuration is currently minimal — just VLANs and interface definitions.

### 1.8 Check interface traffic counters

Even with no user traffic, the wired uplinks are carrying control-plane packets. Check the counters:

```
spine-1# show interfaces counters
```

Ports `1/1/1` and `1/1/2` should show non-zero packet and byte counts that grow each time you run the command. All other ports show zeros — they have no physical connection.

Drill into a single interface for a clean view:

```
spine-1# show interfaces counters 1/1/1
```

Check only the error and drop columns across all interfaces:

```
spine-1# show interfaces counters errors
```

In a healthy fabric, errors and drops should all be zero.

Reset the counters and watch them climb from zero:

```
spine-1# clear interface counters
spine-1# show interfaces counters 1/1/1
```

---

**Lab 1 complete. You can now navigate CLI modes, read interface and LLDP state, check traffic counters, and understand the physical topology.**

---

## Lab 2 — VLAN Configuration

**Objective:** Create VLANs, name them, and assign access ports. Verify the configuration persists and shows correctly.

**Time:** ~25 minutes

**Switches used:** leaf-1, leaf-2

---

### Background

In a spine-leaf fabric, leaf switches connect to end hosts. Access ports carry a single VLAN (untagged). Trunk ports (uplinks to spines) carry multiple VLANs tagged.

In this lab you will:
- Create two new VLANs on both leaf switches
- Assign access ports to those VLANs
- Verify the configuration

### 2.1 Create VLANs on leaf-1

Connect to leaf-1:

```bash
ssh admin@localhost -p 22883
```

Create VLAN 200 for a new department:

```
leaf-1# configure terminal
leaf-1(config)# vlan 200
leaf-1(config-vlan-200)# name ENGINEERING
leaf-1(config-vlan-200)# exit
```

Create VLAN 300:

```
leaf-1(config)# vlan 300
leaf-1(config-vlan-300)# name GUEST_WIFI
leaf-1(config-vlan-300)# exit
```

### 2.2 Assign access ports

Put ports 1/1/1 through 1/1/4 in VLAN 200 (Engineering):

```
leaf-1(config)# interface 1/1/1
leaf-1(config-if)# description Engineering-PC-1
leaf-1(config-if)# vlan access 200
leaf-1(config-if)# exit

leaf-1(config)# interface 1/1/2
leaf-1(config-if)# description Engineering-PC-2
leaf-1(config-if)# vlan access 200
leaf-1(config-if)# exit
```

Put ports 1/1/5 and 1/1/6 in VLAN 300 (Guest WiFi):

```
leaf-1(config)# interface 1/1/5
leaf-1(config-if)# description Guest-AP-1
leaf-1(config-if)# vlan access 300
leaf-1(config-if)# exit

leaf-1(config)# interface 1/1/6
leaf-1(config-if)# description Guest-AP-2
leaf-1(config-if)# vlan access 300
leaf-1(config-if)# exit

leaf-1(config)# end
```

### 2.3 Verify

Check that the VLANs exist:

```
leaf-1# show vlan
```

Inspect an individual port to confirm VLAN assignment:

```
leaf-1# show interfaces 1/1/1
leaf-1# show interfaces 1/1/5
```

Look at the running config to see the full picture:

```
leaf-1# show running-config
```

### 2.4 Repeat on leaf-2

Connect to leaf-2 in a second terminal:

```bash
ssh admin@localhost -p 22884
```

Repeat the same configuration on leaf-2. In a real network, both leaf switches need the same VLANs so traffic can flow across the fabric.

```
leaf-2# configure terminal
leaf-2(config)# vlan 200
leaf-2(config-vlan-200)# name ENGINEERING
leaf-2(config-vlan-200)# exit
leaf-2(config)# vlan 300
leaf-2(config-vlan-300)# name GUEST_WIFI
leaf-2(config-vlan-300)# exit
leaf-2(config)# end
```

### 2.5 Save the configuration

On both leaf switches:

```
leaf-1# write memory
leaf-2# write memory
```

### Challenge

> What VLAN ID range is valid on AOS-CX? Try to create VLAN 4095 and see what happens.

> What happens if you try to delete VLAN 1?

---

**Lab 2 complete. You can now create VLANs, name them, assign access ports, and save configuration.**

---

## Lab 3 — Layer 3 Interfaces and Static Routing

**Objective:** Assign IP addresses to the uplink interfaces, configure static routes, and verify the routing table.

**Time:** ~30 minutes

**Switches used:** spine-1, spine-2, leaf-1, leaf-2

---

### Background

The spine-leaf fabric needs Layer 3 (IP) on the uplink interfaces so traffic can be routed between segments. In this lab you will:

- Assign point-to-point /30 subnets to each uplink
- Configure a static default route on each leaf switch pointing to its spines
- Verify routing tables
- Use `ping` and `traceroute` to test reachability

### IP Address Plan

| Link | Interface | IP Address |
|------|-----------|------------|
| spine-1 → leaf-1 | spine-1: 1/1/1 | 10.0.1.1/30 |
| spine-1 → leaf-1 | leaf-1: 1/1/49 | 10.0.1.2/30 |
| spine-1 → leaf-2 | spine-1: 1/1/2 | 10.0.2.1/30 |
| spine-1 → leaf-2 | leaf-2: 1/1/49 | 10.0.2.2/30 |
| spine-2 → leaf-1 | spine-2: 1/1/1 | 10.0.3.1/30 |
| spine-2 → leaf-1 | leaf-1: 1/1/50 | 10.0.3.2/30 |
| spine-2 → leaf-2 | spine-2: 1/1/2 | 10.0.4.1/30 |
| spine-2 → leaf-2 | leaf-2: 1/1/50 | 10.0.4.2/30 |

Loopback addresses (for router-id later):

| Switch  | Address   |
|---------|-----------|
| spine-1 | 10.255.0.1 |
| spine-2 | 10.255.0.2 |
| leaf-1  | 10.255.0.3 |
| leaf-2  | 10.255.0.4 |

### 3.1 Configure spine-1

```
spine-1# configure terminal

spine-1(config)# interface 1/1/1
spine-1(config-if)# ip address 10.0.1.1/30
spine-1(config-if)# exit

spine-1(config)# interface 1/1/2
spine-1(config-if)# ip address 10.0.2.1/30
spine-1(config-if)# exit

spine-1(config)# end
```

### 3.2 Configure spine-2

```
spine-2# configure terminal

spine-2(config)# interface 1/1/1
spine-2(config-if)# ip address 10.0.3.1/30
spine-2(config-if)# exit

spine-2(config)# interface 1/1/2
spine-2(config-if)# ip address 10.0.4.1/30
spine-2(config-if)# exit

spine-2(config)# end
```

### 3.3 Configure leaf-1

```
leaf-1# configure terminal

leaf-1(config)# interface 1/1/49
leaf-1(config-if)# ip address 10.0.1.2/30
leaf-1(config-if)# exit

leaf-1(config)# interface 1/1/50
leaf-1(config-if)# ip address 10.0.3.2/30
leaf-1(config-if)# exit

# Default route via spine-1 (primary path)
leaf-1(config)# ip route 0.0.0.0/0 10.0.1.1

leaf-1(config)# end
```

### 3.4 Configure leaf-2

```
leaf-2# configure terminal

leaf-2(config)# interface 1/1/49
leaf-2(config-if)# ip address 10.0.2.2/30
leaf-2(config-if)# exit

leaf-2(config)# interface 1/1/50
leaf-2(config-if)# ip address 10.0.4.2/30
leaf-2(config-if)# exit

leaf-2(config)# ip route 0.0.0.0/0 10.0.2.1

leaf-2(config)# end
```

### 3.5 Verify the routing tables

On each switch:

```
spine-1# show ip route
spine-2# show ip route
leaf-1# show ip route
leaf-2# show ip route
```

On `leaf-1` you should see:

```
Codes: K - kernel, C - connected, S - static, B - BGP

K    0.0.0.0/0 [0/0]
C    10.0.1.0/30 is directly connected, 1/1/49
C    10.0.3.0/30 is directly connected, 1/1/50
S    0.0.0.0/0 via 10.0.1.1 [1/0]
```

Check the L3 interface summary:

```
leaf-1# show ip interface
```

### 3.6 Test with ping and traceroute

From leaf-1, ping spine-1's interface:

```
leaf-1# ping 10.0.1.1
```

From leaf-1, ping toward spine-2 (which should use the default route):

```
leaf-1# ping 10.0.3.1
```

Trace the path:

```
leaf-1# traceroute 10.0.4.1
```

### 3.7 Simulate a link failure with shutdown

Shut down the uplink on spine-1 toward leaf-1 and observe how the topology changes:

```
spine-1# configure terminal
spine-1(config)# interface 1/1/1
spine-1(config-if)# shutdown
spine-1(config-if)# end
```

Now check the effects immediately:

```
spine-1# show lldp neighbors
spine-1# show interfaces counters
spine-1# show ip route
```

Expected: `leaf-1` disappears from `show lldp neighbors`. Port `1/1/1` shows zero counters. Any static or dynamic routes that depended on that link are affected.

Restore the link:

```
spine-1# configure terminal
spine-1(config)# interface 1/1/1
spine-1(config-if)# no shutdown
spine-1(config-if)# end
spine-1# show lldp neighbors
```

The neighbor reappears. This exercise mimics a real troubleshooting scenario: a port goes dark, LLDP drops, routing adjacencies fall, traffic fails. Knowing which command caused it (and how to reverse it) is a core operational skill.

### 3.8 Add a static route on the spines

The spines need to know how to reach the leaf networks. Add a static route on spine-1 pointing to the leaf-1 subnet:

```
spine-1# configure terminal
spine-1(config)# ip route 10.0.3.0/30 10.0.1.2
spine-1(config)# end
spine-1# show ip route
```

### 3.9 Save all configurations

On each switch:

```
write memory
```

### Challenge

> What is the problem with a single static default route on leaf-1? What happens if spine-1 goes down? How would you add a second static route as a backup path?

> Add a second default route on leaf-1 via `10.0.3.1` (spine-2). Does `show ip route` show both? In a real switch, you can set an administrative distance to prefer one over the other.

---

**Lab 3 complete. You can now assign IP addresses to interfaces, configure static routes, and verify Layer 3 reachability.**

---

## Lab 4 — BGP Configuration

**Objective:** Replace static routing with eBGP. Configure BGP peering between the spine and leaf switches, advertise networks, and verify session establishment and route exchange.

**Time:** ~35 minutes

**Switches used:** spine-1, spine-2, leaf-1, leaf-2

**Prerequisite:** Lab 3 IP addresses must be configured on all uplinks.

---

### Background

BGP (Border Gateway Protocol) is the routing protocol of the internet and is widely used inside data centers to distribute routes dynamically. In a spine-leaf fabric, eBGP (external BGP — different AS numbers) is commonly used because it is simple to configure and scales well.

Each switch gets its own AS number. BGP peers are configured by IP address. Once a session is established, each router advertises the prefixes it knows about.

### AS Number Plan

| Switch  | AS Number |
|---------|-----------|
| spine-1 | 65001     |
| spine-2 | 65002     |
| leaf-1  | 65101     |
| leaf-2  | 65102     |

Peering sessions to configure:

| Peer A | Peer B | Session IPs |
|--------|--------|-------------|
| spine-1 (65001) | leaf-1 (65101) | 10.0.1.1 ↔ 10.0.1.2 |
| spine-1 (65001) | leaf-2 (65102) | 10.0.2.1 ↔ 10.0.2.2 |
| spine-2 (65002) | leaf-1 (65101) | 10.0.3.1 ↔ 10.0.3.2 |
| spine-2 (65002) | leaf-2 (65102) | 10.0.4.1 ↔ 10.0.4.2 |

### 4.1 Configure BGP on spine-1

```
spine-1# configure terminal
spine-1(config)# router bgp 65001
spine-1(config-router)# bgp router-id 10.255.0.1

# Peer with leaf-1
spine-1(config-router)# neighbor 10.0.1.2 remote-as 65101

# Peer with leaf-2
spine-1(config-router)# neighbor 10.0.2.2 remote-as 65102

# Advertise the directly connected subnets
spine-1(config-router)# network 10.0.1.0/30
spine-1(config-router)# network 10.0.2.0/30

spine-1(config-router)# end
```

### 4.2 Configure BGP on spine-2

```
spine-2# configure terminal
spine-2(config)# router bgp 65002
spine-2(config-router)# bgp router-id 10.255.0.2
spine-2(config-router)# neighbor 10.0.3.2 remote-as 65101
spine-2(config-router)# neighbor 10.0.4.2 remote-as 65102
spine-2(config-router)# network 10.0.3.0/30
spine-2(config-router)# network 10.0.4.0/30
spine-2(config-router)# end
```

### 4.3 Configure BGP on leaf-1

```
leaf-1# configure terminal
leaf-1(config)# router bgp 65101
leaf-1(config-router)# bgp router-id 10.255.0.3

# Peer with spine-1
leaf-1(config-router)# neighbor 10.0.1.1 remote-as 65001

# Peer with spine-2
leaf-1(config-router)# neighbor 10.0.3.1 remote-as 65002

# Advertise the directly connected subnets
leaf-1(config-router)# network 10.0.1.0/30
leaf-1(config-router)# network 10.0.3.0/30

leaf-1(config-router)# end
```

### 4.4 Configure BGP on leaf-2

```
leaf-2# configure terminal
leaf-2(config)# router bgp 65102
leaf-2(config-router)# bgp router-id 10.255.0.4
leaf-2(config-router)# neighbor 10.0.2.1 remote-as 65001
leaf-2(config-router)# neighbor 10.0.4.1 remote-as 65002
leaf-2(config-router)# network 10.0.2.0/30
leaf-2(config-router)# network 10.0.4.0/30
leaf-2(config-router)# end
```

### 4.5 Verify BGP sessions

Check that all peers are Established:

```
spine-1# show bgp summary
```

Expected output:

```
BGP router identifier 10.255.0.1, local AS number 65001

Neighbor         AS         MsgRcvd    MsgSent    Up/Down      State/PfxRcd
------------------------------------------------------------------------
10.0.1.2         65101      151        151        00:04:17     Established (4)
10.0.2.2         65102      151        151        00:04:17     Established (4)
```

Get detailed session information:

```
spine-1# show bgp neighbors
spine-1# show bgp neighbors 10.0.1.2
```

### 4.6 Verify route exchange

Check the routing table — BGP-learned routes appear with a `B` prefix:

```
spine-1# show ip route
leaf-1# show ip route
```

On `leaf-1` you should now see routes from both spine switches. With eBGP, leaf-1 has two paths to reach any other leaf — one via spine-1 and one via spine-2. This provides redundancy: if one spine fails, the other path continues to carry traffic.

### 4.7 Remove static routes (optional)

Now that BGP is advertising routes dynamically, the static default routes from Lab 3 are redundant. Remove them:

```
leaf-1# configure terminal
leaf-1(config)# no ip route 0.0.0.0/0 10.0.1.1
leaf-1(config)# end
leaf-1# show ip route
```

Confirm BGP routes are still present without the static route.

### 4.8 Save all configurations

```
spine-1# write memory
spine-2# write memory
leaf-1# write memory
leaf-2# write memory
```

### 4.9 Explore with the REST API

The same state you configured via CLI is accessible through the REST API. Open a new terminal:

```bash
# Login and capture the auth token
TOKEN=$(curl -si -X POST http://localhost:18881/rest/v10.04/login \
  -d "username=admin&password=admin" \
  | grep -i x-auth-token | awk '{print $2}' | tr -d '\r')

# Check system info
curl -s -H "x-auth-token: $TOKEN" \
  http://localhost:18881/rest/v10.04/system | python3 -m json.tool

# Check interface 1/1/1 (note %2F encoding)
curl -s -H "x-auth-token: $TOKEN" \
  http://localhost:18881/rest/v10.04/system/interfaces/1%2F1%2F1 | python3 -m json.tool
```

Browse the interactive API docs at: http://localhost:18881/docs

### Challenge

> **Dual-path redundancy:** BGP at each leaf has two paths to every destination (one via each spine). This is the key benefit of a spine-leaf fabric. Describe in your own words why this is better than a traditional three-tier network with a spanning tree.

> **AS path isolation:** In eBGP, each AS is a routing domain. What prevents a route advertised by leaf-1 from being re-advertised by spine-1 back to leaf-1 (route reflection)? Look at the AS_PATH attribute concept in BGP.

> **Add a network:** Create a new "server" subnet on leaf-1 (e.g., `10.100.1.0/24`) using a static route and advertise it via BGP. Verify that spine-1 and spine-2 learn about it.

---

**Lab 4 complete. You have configured a full eBGP spine-leaf fabric with dynamic route exchange.**

---

## Lab 5 — OSPF Configuration

**Objective:** Configure OSPF as an alternative to BGP for dynamic routing. Assign interfaces to OSPF areas, verify neighbor adjacencies, inspect the link-state database, and compare OSPF behavior with the BGP lab.

**Time:** ~35 minutes

**Switches used:** spine-1, spine-2, leaf-1, leaf-2

**Prerequisite:** Lab 3 IP addresses must be configured on all uplinks. (BGP from Lab 4 can remain or be removed — they are independent.)

---

### Background

OSPF (Open Shortest Path First) is a link-state routing protocol. Each router floods information about its own links to every other router in the area. Every router then independently runs the Dijkstra SPF algorithm to compute shortest paths.

Key differences from BGP:
- OSPF is an IGP (Interior Gateway Protocol) — used inside a single organization
- Neighbors are discovered automatically via Hello packets on shared links
- Convergence after a topology change is fast (seconds, not minutes)
- OSPF uses a cost metric based on bandwidth; BGP uses AS-path and policy

In this lab you will use OSPF area 0 (the backbone area). All OSPF routers must connect to area 0.

### OSPF IP Address Plan

Use the same addresses from Lab 3:

| Link | spine-1 | leaf-1/leaf-2 |
|------|---------|---------------|
| spine-1 → leaf-1 | 10.0.1.1/30 | 10.0.1.2/30 |
| spine-1 → leaf-2 | 10.0.2.1/30 | 10.0.2.2/30 |
| spine-2 → leaf-1 | 10.0.3.1/30 | 10.0.3.2/30 |
| spine-2 → leaf-2 | 10.0.4.1/30 | 10.0.4.2/30 |

Router IDs:

| Switch  | Router ID  |
|---------|------------|
| spine-1 | 10.255.0.1 |
| spine-2 | 10.255.0.2 |
| leaf-1  | 10.255.0.3 |
| leaf-2  | 10.255.0.4 |

### 5.1 Configure OSPF on spine-1

Assign each uplink interface to area 0, then enable the OSPF process:

```
spine-1# configure terminal

spine-1(config)# interface 1/1/1
spine-1(config-if)# ip address 10.0.1.1/30
spine-1(config-if)# ip ospf area 0
spine-1(config-if)# exit

spine-1(config)# interface 1/1/2
spine-1(config-if)# ip address 10.0.2.1/30
spine-1(config-if)# ip ospf area 0
spine-1(config-if)# exit

spine-1(config)# router ospf 1
spine-1(config-router-ospf-1)# router-id 10.255.0.1
spine-1(config-router-ospf-1)# passive-interface mgmt
spine-1(config-router-ospf-1)# end
```

> `passive-interface mgmt` suppresses OSPF Hello packets on the management interface. It is good practice to always suppress OSPF on interfaces that face end hosts or management networks.

### 5.2 Configure OSPF on spine-2

```
spine-2# configure terminal

spine-2(config)# interface 1/1/1
spine-2(config-if)# ip address 10.0.3.1/30
spine-2(config-if)# ip ospf area 0
spine-2(config-if)# exit

spine-2(config)# interface 1/1/2
spine-2(config-if)# ip address 10.0.4.1/30
spine-2(config-if)# ip ospf area 0
spine-2(config-if)# exit

spine-2(config)# router ospf 1
spine-2(config-router-ospf-1)# router-id 10.255.0.2
spine-2(config-router-ospf-1)# passive-interface mgmt
spine-2(config-router-ospf-1)# end
```

### 5.3 Configure OSPF on leaf-1

```
leaf-1# configure terminal

leaf-1(config)# interface 1/1/49
leaf-1(config-if)# ip address 10.0.1.2/30
leaf-1(config-if)# ip ospf area 0
leaf-1(config-if)# exit

leaf-1(config)# interface 1/1/50
leaf-1(config-if)# ip address 10.0.3.2/30
leaf-1(config-if)# ip ospf area 0
leaf-1(config-if)# exit

leaf-1(config)# router ospf 1
leaf-1(config-router-ospf-1)# router-id 10.255.0.3
leaf-1(config-router-ospf-1)# passive-interface mgmt
leaf-1(config-router-ospf-1)# end
```

### 5.4 Configure OSPF on leaf-2

```
leaf-2# configure terminal

leaf-2(config)# interface 1/1/49
leaf-2(config-if)# ip address 10.0.2.2/30
leaf-2(config-if)# ip ospf area 0
leaf-2(config-if)# exit

leaf-2(config)# interface 1/1/50
leaf-2(config-if)# ip address 10.0.4.2/30
leaf-2(config-if)# ip ospf area 0
leaf-2(config-if)# exit

leaf-2(config)# router ospf 1
leaf-2(config-router-ospf-1)# router-id 10.255.0.4
leaf-2(config-router-ospf-1)# passive-interface mgmt
leaf-2(config-router-ospf-1)# end
```

### 5.5 Verify the OSPF process

Check that OSPF is running and has formed neighbors:

```
spine-1# show ip ospf
```

Expected output:

```
 Routing Process OSPF 1 with ID 10.255.0.1
 Process uptime: 00:02:14
 Number of areas: 1
 Number of active interfaces: 2
 Number of neighbors: 2

 Area 0:
   Number of interfaces: 2
   SPF algorithm executed once
```

### 5.6 Verify OSPF neighbors

```
spine-1# show ip ospf neighbors
```

Expected output:

```
Neighbor ID      Pri   State          Dead Time    Address          Interface
------------------------------------------------------------------------------
<leaf-1-rid>     1     Full/DR        00:00:38     10.0.1.2         1/1/1
<leaf-2-rid>     1     Full/DR        00:00:35     10.0.2.2         1/1/2
```

A state of `Full` means the neighbor relationship is complete and LSAs have been exchanged. This is the desired state.

Check neighbors on a leaf switch — it should show both spines:

```
leaf-1# show ip ospf neighbors
```

### 5.7 Inspect the OSPF interface detail

```
spine-1# show ip ospf interface
```

This shows per-interface OSPF parameters: area assignment, cost, Hello/Dead timers, and DR/BDR election state. Point-to-point links do not run DR/BDR election, but the simulator shows DR for simplicity.

### 5.8 Examine the link-state database

```
spine-1# show ip ospf database
```

The link-state database (LSDB) contains Router LSAs — one per OSPF router in the area. Each router floods its own LSA describing which links it has and their costs. Every router in the area has an identical copy of the LSDB.

### 5.9 Check the routing table

```
spine-1# show ip route
leaf-1# show ip route
```

OSPF-learned routes appear with the `O` prefix and administrative distance 110:

```
Codes: K - kernel, C - connected, S - static, O - OSPF, B - BGP

K    0.0.0.0/0 [0/0]
C    10.0.1.0/30 is directly connected, 1/1/1
C    10.0.2.0/30 is directly connected, 1/1/2
O    10.0.1.2/32 [110/100] via 10.0.1.2, 1/1/1
O    10.0.2.2/32 [110/100] via 10.0.2.2, 1/1/2
```

### 5.10 Tune the OSPF cost

OSPF uses cost to select the best path. Lower cost wins. The default cost is 100. Adjust it on an interface:

```
spine-1# configure terminal
spine-1(config)# interface 1/1/1
spine-1(config-if)# ip ospf cost 10
spine-1(config-if)# end
spine-1# show ip ospf interface
```

Verify the cost change appears in the interface output.

### 5.11 Redistribute static routes into OSPF

If you have static routes configured (from Lab 3), you can advertise them to other OSPF routers:

```
spine-1# configure terminal
spine-1(config)# router ospf 1
spine-1(config-router-ospf-1)# redistribute static
spine-1(config-router-ospf-1)# end
spine-1# show running-config
```

### 5.12 Save all configurations

```
spine-1# write memory
spine-2# write memory
leaf-1# write memory
leaf-2# write memory
```

### Challenge

> **OSPF vs BGP:** Both labs use a spine-leaf fabric with the same IP plan. What are the practical differences between running OSPF and eBGP in this design? Consider: convergence speed, configuration complexity, scalability to hundreds of switches, and policy control.

> **The passive-interface command:** You configured `passive-interface mgmt` on every switch. What would happen if you forgot it on a switch that has a management network connected to other switches? Could rogue OSPF neighbors form?

> **OSPF cost and path selection:** Set `ip ospf cost 1` on the 1/1/1 interface of spine-1 and `ip ospf cost 1000` on 1/1/2. How would this affect which path leaf-1 prefers to reach leaf-2?

> **Multi-area OSPF:** This lab uses only area 0. Research why large networks use multiple areas. What is the role of an ABR (Area Border Router)?

---

**Lab 5 complete. You have configured OSPF across the spine-leaf fabric, verified neighbor adjacencies, and inspected the link-state database.**

---

## Summary

| Lab | Topic | Key Commands |
|-----|-------|-------------|
| 1 | CLI navigation and topology discovery | `show system`, `show interfaces brief`, `show lldp neighbors`, `show interfaces counters`, `?` |
| 2 | VLAN configuration | `vlan`, `name`, `vlan access`, `show vlan` |
| 3 | Layer 3 interfaces and static routing | `ip address`, `ip route`, `show ip route`, `ping`, `traceroute`, `shutdown` |
| 4 | BGP configuration | `router bgp`, `neighbor`, `network`, `show bgp summary`, `show bgp neighbors` |
| 5 | OSPF configuration | `router ospf`, `ip ospf area`, `ip ospf cost`, `show ip ospf neighbors`, `show ip ospf database` |

## Quick Reference

### CLI mode navigation

```
switch# configure terminal           → enters CONFIG mode
switch(config)# interface X          → enters INTERFACE mode
switch(config-if)# exit              → back to CONFIG
switch(config)# router ospf 1        → enters OSPF config mode
switch(config-router-ospf-1)# end    → back to EXEC
switch(config)# router bgp 65001     → enters BGP config mode
switch(config-router)# end           → back to EXEC
switch# exit                         → disconnects
```

### Show commands

```
show version                   Software version
show system                    Uptime, CPU, memory
show interfaces brief          All interfaces in a table
show interfaces <name>         Single interface detail
show vlan                      VLAN table
show lldp neighbors            Physical neighbor table
show interfaces counters        Packet/byte counters for all interfaces
show interfaces counters <name> Counters for a single interface
show interfaces counters errors Error and drop counters
clear interface counters        Reset all interface counters
show ip interface              L3 interface summary
show ip route                  Routing table (C/S/O/B codes)
show ip ospf                   OSPF process summary
show ip ospf neighbors         OSPF neighbor adjacency table
show ip ospf interface         Per-interface OSPF parameters
show ip ospf database          OSPF link-state database
show bgp summary               BGP peer status
show bgp neighbors             BGP session detail
show running-config            Current configuration
show log                       System event log
```

### Saving configuration

```
write memory
copy running-config startup-config
```
