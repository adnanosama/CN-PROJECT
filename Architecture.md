# System Architecture & IP Addressing Plan

## 1. System Overview

This project implements and evaluates **Link-State (LS)** and **Distance-Vector (DV)** unicast routing protocols across two complementary environments:

1. **Discrete-Event Routing Simulator (Python POC):** Models asynchronous control-plane message passing, link propagation delays, link failures/recoveries, and dynamic metric updates across Link-State (`ls_node.py`), Standard Path-Vector DV (`dv_node.py`), and Compact Dictionary-Encoded DV (`dv_node_compact.py`), visualized interactively via `gui_demo.py`.
2. **Live Containerlab + FRRouting (FRR) Validation Lab:** Deploys a 5-router virtual network (`ospf-lab`) running `FRRouting 10.1.1` (`zebra` + `ospfd`) over Linux veth point-to-point links (`frr/ospf_tools.py`) to capture real OSPFv2 wire packets (`.pcapng`) and cross-verify forwarding tables against the simulator (`frr/compare_ospf.py`).

---

## 2. Network Topology Diagrams

### 2.1 Mermaid Topology & Addressing Diagram (5-Router Reference Network)

```mermaid
graph LR
    subgraph R1["Router A (r1) • Lo: 10.255.0.1/32"]
        A((A / r1))
    end
    subgraph R2["Router B (r2) • Lo: 10.255.0.2/32"]
        B((B / r2))
    end
    subgraph R3["Router C (r3) • Lo: 10.255.0.3/32"]
        C((C / r3))
    end
    subgraph R4["Router D (r4) • Lo: 10.255.0.4/32"]
        D((D / r4))
    end
    subgraph R5["Router E (r5) • Lo: 10.255.0.5/32"]
        E((E / r5))
    end

    A ---|"10.0.0.0/30<br/>eth1 (.1) ↔ eth1 (.2)<br/>Cost: 1"| B
    A ---|"10.0.0.4/30<br/>eth2 (.5) ↔ eth1 (.6)<br/>Cost: 4"| C
    B ---|"10.0.0.8/30<br/>eth2 (.9) ↔ eth2 (.10)<br/>Cost: 2"| C
    B ---|"10.0.0.12/30<br/>eth3 (.13) ↔ eth1 (.14)<br/>Cost: 5"| D
    C ---|"10.0.0.16/30<br/>eth3 (.17) ↔ eth2 (.18)<br/>Cost: 1"| D
    C ---|"10.0.0.20/30<br/>eth4 (.21) ↔ eth1 (.22)<br/>Cost: 3"| E
    D ---|"10.0.0.24/30<br/>eth3 (.25) ↔ eth2 (.26)<br/>Cost: 2"| E
```

### 2.2 ASCII Topology Overview

```text
               10.0.0.12/30 (Cost: 5)
         [r2 / B]------------------[r4 / D]
         10.255.0.2/32             10.255.0.4/32
          /      \                  /      \
  Cost: 1/        \Cost: 2  Cost: 1/        \Cost: 2
10.0.0.0/30    10.0.0.8/30  10.0.0.16/30  10.0.0.24/30
        /          \              /          \
   [r1 / A]---------[r3 / C]-----------------[r5 / E]
   10.255.0.1/32    10.255.0.3/32            10.255.0.5/32
        10.0.0.4/30 (Cost: 4)     10.0.0.20/30 (Cost: 3)
```

---

## 3. Devices & Software Architecture

### 3.1 Virtual Network Devices (Containerlab + FRRouting)

| Node ID | Container Name | Hostname | Docker Image | Active Daemons | OSPF Router-ID | Role |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **A** | `clab-ospf-lab-r1` | `r1` | `quay.io/frrouting/frr:10.1.1` | `zebra`, `ospfd` | `10.255.0.1` | Edge / Ingress Router (2 links) |
| **B** | `clab-ospf-lab-r2` | `r2` | `quay.io/frrouting/frr:10.1.1` | `zebra`, `ospfd` | `10.255.0.2` | Transit Core Router (3 links) |
| **C** | `clab-ospf-lab-r3` | `r3` | `quay.io/frrouting/frr:10.1.1` | `zebra`, `ospfd` | `10.255.0.3` | Central Transit Hub (4 links) |
| **D** | `clab-ospf-lab-r4` | `r4` | `quay.io/frrouting/frr:10.1.1` | `zebra`, `ospfd` | `10.255.0.4` | Transit Core Router (3 links) |
| **E** | `clab-ospf-lab-r5` | `r5` | `quay.io/frrouting/frr:10.1.1` | `zebra`, `ospfd` | `10.255.0.5` | Edge / Egress Router (2 links) |

### 3.2 Host Control & Simulation Components

| Component | File(s) | Responsibility |
| :--- | :--- | :--- |
| **Discrete-Event Engine** | `engine.py` | Priority-queue event scheduler managing simulation clock (`now`), link delays, `fail()`, `recover()`, and `set_cost()`. |
| **Routing Agents** | `ls_node.py`, `dv_node.py`, `dv_node_compact.py` | Implements Link-State LSA flooding + Dijkstra SPF, Standard Path-Vector DV, and Compact Code-Mapped DV. |
| **Telemetry & Metrics** | `metrics.py` | Records convergence time, message counts, serialized byte overhead, and forwarding table mutations per convergence window. |
| **Interactive Visualizer** | `gui_demo.py` | Tkinter GUI rendering live topology state, animated in-flight packets, fault injection, and per-router FIB tables. |
| **FRR Orchestrator & Validator** | `frr/ospf_tools.py`, `frr/compare_ospf.py` | Generates Containerlab configs, injects link faults via `docker exec`, polls `vtysh` OSPF RIBs, and verifies cost/next-hop parity. |

---

## 4. IP Addressing Plan & Subnets

### 4.1 Loopback & Router-ID Addressing (`10.255.0.0/24`)

Each router advertises a `/32` loopback prefix into **OSPF Area `0.0.0.0`** as its reachable destination endpoint and OSPF Router-ID (configured with stub interface cost `1`).

| Router | Container | Loopback Interface | IPv4 Address / Prefix | OSPF Area | Loopback Cost |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **A** | `r1` | `lo` | `10.255.0.1/32` | `0.0.0.0` (Area 0) | `1` |
| **B** | `r2` | `lo` | `10.255.0.2/32` | `0.0.0.0` (Area 0) | `1` |
| **C** | `r3` | `lo` | `10.255.0.3/32` | `0.0.0.0` (Area 0) | `1` |
| **D** | `r4` | `lo` | `10.255.0.4/32` | `0.0.0.0` (Area 0) | `1` |
| **E** | `r5` | `lo` | `10.255.0.5/32` | `0.0.0.0` (Area 0) | `1` |

### 4.2 Point-to-Point Link Addressing (`10.0.0.0/16` Pool, `/30` Subnets)

All inter-router links use `/30` subnets allocated sequentially from `10.0.0.0`, configured with `ip ospf network point-to-point`, `hello-interval 1`, and `dead-interval 4`.

| Link | Subnet (CIDR) | Endpoint A (Device : If : IP) | Endpoint B (Device : If : IP) | Broadcast | OSPF / Sim Cost | Sim Delay |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **A – B** | `10.0.0.0/30` | `r1` (`A`) : `eth1` : `10.0.0.1/30` | `r2` (`B`) : `eth1` : `10.0.0.2/30` | `10.0.0.3` | `1` | `1.0 s` |
| **A – C** | `10.0.0.4/30` | `r1` (`A`) : `eth2` : `10.0.0.5/30` | `r3` (`C`) : `eth1` : `10.0.0.6/30` | `10.0.0.7` | `4` | `1.0 s` |
| **B – C** | `10.0.0.8/30` | `r2` (`B`) : `eth2` : `10.0.0.9/30` | `r3` (`C`) : `eth2` : `10.0.0.10/30` | `10.0.0.11` | `2` | `1.0 s` |
| **B – D** | `10.0.0.12/30` | `r2` (`B`) : `eth3` : `10.0.0.13/30` | `r4` (`D`) : `eth1` : `10.0.0.14/30` | `10.0.0.15` | `5` | `1.0 s` |
| **C – D** | `10.0.0.16/30` | `r3` (`C`) : `eth3` : `10.0.0.17/30` | `r4` (`D`) : `eth2` : `10.0.0.18/30` | `10.0.0.19` | `1` | `1.0 s` |
| **C – E** | `10.0.0.20/30` | `r3` (`C`) : `eth4` : `10.0.0.21/30` | `r5` (`E`) : `eth1` : `10.0.0.22/30` | `10.0.0.23` | `3` | `1.0 s` |
| **D – E** | `10.0.0.24/30` | `r4` (`D`) : `eth3` : `10.0.0.25/30` | `r5` (`E`) : `eth2` : `10.0.0.26/30` | `10.0.0.27` | `2` | `1.0 s` |

### 4.3 Additional Benchmark Topologies

| Topology File | Nodes | Links | Addressing Scheme in FRR Lab (`ospf_tools.py gen`) |
| :--- | :--- | :--- | :--- |
| `topo_3node.json` | 3 (`A`–`C`) | 2 (Linear chain) | Loopbacks `10.255.0.1–3/32`; links `10.0.0.0/30`, `10.0.0.4/30` |
| `topo_10.json` | 10 (`N0`–`N9`) | 15 (Random connected) | Loopbacks `10.255.0.1–10/32`; links `10.0.0.0/30` through `10.0.0.56/30` |
| `topo_50.json` | 50 (`N0`–`N49`) | 75 (Scale benchmark) | Evaluated in Python discrete-event benchmark (`run_routing_benchmark.py`) |

---

## 5. Protocols, Ports & IPC Channels

| Layer / Plane | Protocol / Mechanism | Port / Protocol ID | Endpoints | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **Routing Control Plane (Wire)** | **OSPFv2** | **IP Protocol `89`** (Multicast `224.0.0.5`) | `r1`–`r5` `eth1`–`eth4` | Neighbor discovery (`Hello`), database sync (`DBD`), and topology flooding (`LSR`, `LSU`, `LSAck`). |
| **Data Plane Verification** | **ICMP / IPv4** | **IP Protocol `1`** (`Type 8 / 0`) | `10.255.0.1` ↔ `10.255.0.5` | End-to-end reachability and path failover verification across loopback interfaces. |
| **FRR Daemon VTY (OSPF)** | **TCP (Telnet/VTY)** | **`127.0.0.1:2604`** | Localhost inside each `r1`–`r5` container | `ospfd` CLI management interface (`ospfd_options=" -A 127.0.0.1"`). |
| **FRR Daemon VTY (Zebra)** | **TCP (Telnet/VTY)** | **`127.0.0.1:2601`** | Localhost inside each `r1`–`r5` container | `zebra` RIB/FIB CLI interface (`zebra_options=" -A 127.0.0.1 -s 90000000"`). |
| **FRR Intra-Container IPC** | **ZAPI (Zebra API)** | Unix Domain Socket (`/var/run/frr/zserv.api`) | `ospfd` ↔ `zebra` ↔ Linux Kernel | Installs best OSPF routes from `ospfd` into `zebra` and programs Linux kernel routing tables. |
| **Lab Control & Telemetry** | **Docker Exec / `vtysh`** | Host Linux IPC (`docker exec`) | Host Python (`ospf_tools.py`) ↔ `clab-ospf-lab-r*` | Injects `ip link set down/up`, updates `ip ospf cost`, and dumps `show ip route ospf json`. |
| **Simulator GUI** | **Local Desktop UI** | None (In-process Python Tkinter) | Localhost (`gui_demo.py`) | Renders topology, packet animations, and routing tables without opening network sockets. |

---

## 6. Communication & Control Flows

### 6.1 Link-State (OSPFv2 / `LSNode`) Convergence Flow

```text
[r1 / A]                   [r2 / B]                   [r3 / C]                   [r4 / D]                   [r5 / E]
   |--- OSPF Hello (1s) ----->|                          |                          |                          |
   |<-- OSPF Hello (2-Way) ---|                          |                          |                          |
   |--- Router-LSA (seq=1) -->|--- Flood LSA (r1) ------>|--- Flood LSA (r1) ------>|--- Flood LSA (r1) ------>|
   |<-- LSAck ----------------|<-- LSAck ----------------|<-- LSAck ----------------|<-- LSAck ----------------|
   |                          |                          |                          |                          |
   +--- SPF Throttle (50ms) ->+--- SPF Throttle (50ms) ->+--- SPF Throttle (50ms) ->+--- SPF Throttle (50ms) ->+
   |    Install FIB via ZAPI  |    Install FIB via ZAPI  |    Install FIB via ZAPI  |    Install FIB via ZAPI  |
```

1. **Adjacency Formation:** Routers exchange OSPF `Hello` packets (`IP proto 89`, `224.0.0.5`) every `1 s` on point-to-point `/30` links and transition to `FULL` adjacency.
2. **Reliable LSA Flooding:** Each router originates a Router-LSA containing its attached links and costs, flooding it hop-by-hop across Area `0` with duplicate suppression (`(origin, seq)`) and explicit acknowledgments.
3. **SPF & FIB Programming:** After the SPF throttle timer (`50 ms` initial delay in FRR; `0.1 s` debounce in `LSNode`), each node runs Dijkstra's SPF algorithm to populate its forwarding table (`A → E` selects `A → B → C → D → E` at total metric `6`, or `7` in FRR including `r5`'s loopback stub cost `1`).

### 6.2 Distance-Vector (`DVNode` & Compact `DVNode`) Exchange Flow

1. **Vector Advertisement:** Nodes exchange distance vectors with direct neighbors containing `{destination: (cost, path)}`.
   - **Standard DV (`dv_node.py`):** Serializes full string node IDs in JSON payloads.
   - **Compact DV (`dv_node_compact.py`):** Maps node IDs to compact integer/short codes (`code_to_id`) to reduce serialized control-plane byte overhead while preserving identical loop-free path vectors.
2. **Bellman-Ford Relaxation & Loop Avoidance:** On receiving a neighbor's vector, each node checks path-vector membership (preventing count-to-infinity routing loops) and updates its next-hop entry whenever `link_cost + neighbor_cost` improves or the current next-hop's path changes.
3. **Triggered Updates:** Table changes immediately trigger outbound DV updates to active neighbors until quiescence.

### 6.3 Fault Injection & Re-Convergence Flow (`fail` / `recover` / `set_cost`)

```text
Operator / Script (gui_demo.py or ospf_tools.py)
   │
   ├─► 1. Fault Trigger: `ip link set eth2 down` on r2 (or `sim.fail("B", "C")`)
   │
   ├─► 2. Detection:
   │      • Simulator: Immediate local link-down callback at t = now
   │      • Live FRR: Interface carrier down (immediate) or OSPF Dead Timer expiry (4 s)
   │
   ├─► 3. Control-Plane Re-Flood / Re-Advertisement:
   │      • LS / OSPF: r2 & r3 originate updated Router-LSAs removing 10.0.0.8/30
   │      • DV: r2 & r3 invalidate routes traversing B–C and send triggered updates
   │
   └─► 4. Reroute & Verification:
          • Path A → E shifts from A-B-C-D-E (cost 6) to A-C-D-E (cost 7)
          • `compare_ospf.py` validates 100% next-hop & cost parity (`FRR_cost - Sim_cost == 1`)
```