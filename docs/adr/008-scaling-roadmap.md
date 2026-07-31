# ADR-008: Scaling Roadmap for Broadcast Production Environments

## Status

Proposed

## Date

2026-07-31

## Context

The current deployment uses a multi-container Pod to work around the MXL SDK's file unlinking behavior (ADR-007). While functional for development and demonstration, this architecture does not scale to broadcast production environments where:

- Dozens of independent media functions (cameras, mixers, graphics, replay, playout) run as separate workloads
- Media functions have different lifecycle, scaling, and fault-isolation requirements
- Functions may need to run across multiple nodes for capacity and redundancy
- Teams independently develop and deploy media functions

A single pod containing all media functions violates these requirements — it couples lifecycles, prevents independent scaling, and limits capacity to a single node.

## Current Limitation

The MXL SDK (Flow API v1.0) unlinks discrete flow files (video) after `mmap()`. This means:
- Video flows are only accessible within the same process namespace
- Cross-pod video sharing is not possible without SDK changes
- Audio flows (continuous ring buffers) remain on the filesystem and work across pods

## Scaling Options

### Option 1: MXL Fabric API (Recommended — Future)

**Status:** "tbc" — not yet released

The Fabric API is the intended production solution for cross-node MXL media exchange. It provides:
- Memory sharing through controlled data movement via RDMA/EFA
- Each media function runs as an independent pod/deployment on its own node
- The Fabric API handles cross-node data movement — no shared filesystem needed
- Zero-copy semantics preserved via RDMA

**Infrastructure readiness:**
- EFA-enabled node group already defined (opt-in via `-c efa_enabled=true`)
- Cluster placement group ensures minimal inter-node latency
- Single-AZ deployment satisfies EFA colocation requirement

**When available:** Migrate from multi-container pod to independent deployments with Fabric API transport.

### Option 2: SDK Change — Stop Unlinking Discrete Flows

**Status:** Requires upstream contribution to [dmf-mxl/mxl](https://github.com/dmf-mxl/mxl)

If the SDK stops unlinking video flow files:
- Separate pods sharing a `local` PV (ADR-006) work for all flow types
- Each media function is an independent Deployment
- Scales horizontally on a single node (limited by node memory for shared tmpfs)
- No cross-node capability

**Scalability:** Single-node only. Suitable for small-to-medium production setups where all functions fit on one high-memory machine.

### Option 3: Shared `/dev/shm` with Privileged Mount Propagation

**Status:** Available now, security trade-off

Use a DaemonSet to pre-create the MXL domain and mount the node's `/dev/shm` with `mountPropagation: Bidirectional`:
- Pods see the host's actual `/dev/shm` including unlinked file descriptors
- Requires `privileged: true` or `CAP_SYS_ADMIN`
- Breaks container isolation guarantees
- Still single-node only

**Scalability:** Single-node. Not recommended for production due to security posture.

### Option 4: Network-Based Media Transport (ST 2110 / NDI)

**Status:** Available now, different architecture

Bypass MXL shared-memory entirely for cross-node flows:
- Each function sends/receives media via network (SMPTE ST 2110, NDI, or similar)
- Standard Kubernetes networking (with EFA for low-latency)
- Independent pods, independent scaling, multi-node
- Higher latency than shared memory (~1-5ms vs ~10μs)

**Scalability:** Multi-node, multi-cluster. Proven in broadcast. But loses MXL's zero-copy advantage.

## Recommendation

| Timeframe | Approach | Scale |
|-----------|----------|-------|
| **Now** | Multi-container pod (ADR-007) | Dev/demo, single pod |
| **Near-term** | Option 2 (SDK fix) + local PV | Single-node production |
| **Future** | Option 1 (Fabric API) + EFA | Multi-node broadcast production |
| **Alternative** | Option 4 (ST 2110) | Multi-node, if latency budget allows |

## Decision

Maintain the current multi-container pod architecture for development. Keep EFA infrastructure pre-provisioned (gated) for the Fabric API. Monitor the MXL project for:

1. Fabric API release announcements
2. SDK changes to discrete flow file lifecycle
3. Community Kubernetes deployment patterns

When the Fabric API ships:
1. Enable EFA node group (`-c efa_enabled=true`)
2. Refactor manifests to independent Deployments per media function
3. Configure Fabric API for cross-node memory transport over EFA
4. Remove multi-container pod constraint

## Consequences

- Current architecture is explicitly acknowledged as non-production
- EFA infrastructure investment is future-proofed for Fabric API adoption
- No over-engineering of workarounds for a known upcoming solution
- Clear migration path documented for when the Fabric API becomes available
