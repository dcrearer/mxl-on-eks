# MXL Cross-Node Flow Replication Architecture

## Overview

Uncompressed video flows are replicated between two EFA-enabled nodes via `mxl-fabrics-proxy`, enabling the MXL writer and reader to operate on separate hosts while maintaining shared-memory semantics on each node.

## Data Flow

```
┌─────────────────── Node A (10.0.2.194) ───────────────────┐     ┌─────────────────── Node B (10.0.2.66) ────────────────────┐
│                                                            │     │                                                            │
│  ┌─────────────────────┐                                   │     │                                   ┌─────────────────────┐  │
│  │  writer-media-       │                                   │     │                                   │  reader-media-       │  │
│  │  function-efa        │                                   │     │                                   │  function-efa        │  │
│  │                      │                                   │     │                                   │                      │  │
│  │  mmap write ──┐      │                                   │     │                      ┌── mmap read │                      │  │
│  └───────────────┼──────┘                                   │     │                      │            └──────────────────────┘  │
│                  ▼                                           │     │                      ▲                                      │
│     /dev/shm/mxl (tmpfs/RAM)                                │     │     /dev/shm/mxl (tmpfs/RAM)                                │
│        ├── domain_def.json                                  │     │        ├── 5fbec3b1-*.mxl-flow/                             │
│        ├── 5fbec3b1-*.mxl-flow/                             │     │        │     ├── data                                      │
│        │     ├── data                                       │     │        │     ├── grains/data.0-4                            │
│        │     ├── grains/data.0-4 (5.5MB each)               │     │        │     └── flow_def.json                             │
│        │     └── flow_def.json                              │     │        └── ...                                             │
│        └── b3bb5be7-*.mxl-flow/                             │     │                      ▲                                      │
│                  │                                           │     │                      │                                      │
│                  ▼                                           │     │                      │                                      │
│  ┌──────────────────────────────┐                           │     │  ┌──────────────────────────────┐                           │
│  │  mxl-fabrics-proxy-publisher │                           │     │  │  mxl-fabrics-proxy-subscriber│                           │
│  │                              │                           │     │  │                              │                           │
│  │  - Reads flows from shm     │   TCP / EFA (port 2283)   │     │  │  - Receives flows from       │                           │
│  │  - Serves to subscribers    │──────────────────────────────────►│  │    publisher                 │                           │
│  │  - HTTP API: :2283          │                           │     │  │  - Writes to local shm       │                           │
│  │  - hostNetwork: true        │                           │     │  │  - HTTP API: :2283           │                           │
│  │  - runAsUser: 0             │                           │     │  │  - hostNetwork: true         │                           │
│  └──────────────────────────────┘                           │     │  └──────────────────────────────┘                           │
│                                                            │     │                                                            │
└────────────────────────────────────────────────────────────┘     └────────────────────────────────────────────────────────────┘
```

## Transport Layer

```
┌──────────────────────────────────────────────────────────────┐
│                      Transport Options                         │
├────────────┬─────────────────┬───────────────────────────────┤
│  Provider  │  Medium         │  Characteristics              │
├────────────┼─────────────────┼───────────────────────────────┤
│  tcp       │  Kernel TCP     │  ~100-500μs latency           │
│            │  stack          │  CPU copies data              │
│            │                 │  ✅ Working now                │
├────────────┼─────────────────┼───────────────────────────────┤
│  efa       │  RDMA via EFA   │  ~10μs latency                │
│            │  hardware       │  Zero-copy DMA                │
│            │                 │  ⏸️ Blocked: IPv6 addressing   │
├────────────┼─────────────────┼───────────────────────────────┤
│  verbs     │  InfiniBand     │  ~1-5μs latency               │
│            │  RDMA           │  Not available on AWS         │
├────────────┼─────────────────┼───────────────────────────────┤
│  shm       │  Shared memory  │  ~0μs (same-host only)        │
│            │  (local)        │  Not applicable cross-node    │
└────────────┴─────────────────┴───────────────────────────────┘
```

## Memory Model (Both Nodes)

All data resides in RAM. No disk is involved at any point.

```
Physical RAM
  └── tmpfs mount (/dev/shm)
        └── /dev/shm/mxl (1777 permissions)
              ├── domain_def.json (122 bytes)
              └── <flow-uuid>.mxl-flow/
                    ├── flow_def.json    (~730 bytes, flow metadata)
                    ├── data             (~2KB, ring buffer control)
                    ├── access           (lock/sync file)
                    └── grains/
                          ├── data.0     (~5.5MB, video frame buffer)
                          ├── data.1
                          ├── data.2
                          ├── data.3
                          └── data.4
```

**Total per flow:** ~27.5MB RAM (5 grain buffers × 5.5MB)

## Pod Placement

```
┌─────────────────────────────────────────────────────────┐
│  Node: ip-10-0-2-194 (c5n.9xlarge, EFA)                │
│  Labels: node.kubernetes.io/efa=true                    │
│          mxl-fabrics-proxy/role=publisher                │
│                                                         │
│  Pods:                                                  │
│    - mxl-fabrics-proxy-publisher  (hostNetwork, EFA)    │
│    - writer-media-function-efa    (hostIPC)             │
├─────────────────────────────────────────────────────────┤
│  Node: ip-10-0-2-66 (c5n.9xlarge, EFA)                 │
│  Labels: node.kubernetes.io/efa=true                    │
│          mxl-fabrics-proxy/role=subscriber              │
│                                                         │
│  Pods:                                                  │
│    - mxl-fabrics-proxy-subscriber (hostNetwork, EFA)    │
│    - reader-media-function-efa    (hostIPC)             │
├─────────────────────────────────────────────────────────┤
│  Node: ip-10-0-2-151 (c6i.4xlarge, Standard)           │
│  Labels: node.kubernetes.io/workload=mxl                │
│                                                         │
│  Pods: (original single-node deployment, unchanged)     │
│    - writer-media-function                              │
│    - reader-media-function                              │
│    - mxl-viewer                                         │
└─────────────────────────────────────────────────────────┘
```

## Current Status

| Component | Status | Notes |
|-----------|--------|-------|
| Writer → `/dev/shm/mxl` on node A | ✅ Working | 2 flows (video + audio) |
| Publisher proxy reads shm | ✅ Working | Runs as root, reads flow segments |
| TCP transport A → B | ✅ Working | Video flow replicated |
| Subscriber proxy writes shm on B | ✅ Working | Video flow materialized |
| Reader can access `/dev/shm/mxl` on B | ✅ Available | Flow files present |
| EFA/RDMA transport | ⏸️ Deferred | IPv6 addressing mismatch (ADR-009) |
| Audio flow replication | ❌ Blocked | Worker SIGFPE crash (upstream bug) |
