# ADR-002: MXL Shared Memory Colocation — Fabric API Not Yet Available

## Status

Accepted

## Date

2026-07-30

## Context

MXL (Media eXchange Layer) provides two APIs for inter-function media exchange:

1. **Flow API (v1.0, available)** — Zero-copy shared-memory access via memory-mapped files in a tmpfs-backed volume (`/dev/shm` or a mounted tmpfs). Requires all communicating media functions to reside on the **same host**.

2. **Fabric API (tbc, not yet released)** — Cross-node memory sharing through controlled data movement using RDMA, EFA, or similar fabric technologies. This API would enable writer and reader functions to run on **different nodes** connected via low-latency networking.

Source: [dmf-mxl/mxl README — APIs section](https://github.com/dmf-mxl/mxl#apis)

> ### Flow API (MXL v1.0 on)
> Enables shared-memory access for zero-copy media workflows.
>
> ### Fabric API (tbc)
> Enables memory sharing through controlled data movement.

The MXL architecture document further states:

> "The MXL library provides a mechanism for sharing ring buffers of Flow and Grains between media functions executing on the same host (bare-metal or containerized) **and/or between media functions executing on hosts connected using fast fabric technologies (RDMA, EFA, etc).**"

However, the Fabric API is listed as "tbc" (to be confirmed) with no implementation or release date available as of July 2026.

## Decision

Since only the Flow API is currently available, the MXL writer, reader, and VNC pods **must be colocated on the same node** and share a common `emptyDir` volume backed by memory (`medium: Memory`). This serves as the MXL domain for zero-copy media exchange.

This reverses the pod anti-affinity approach from ADR-001. Instead:
- Writer, reader, and VNC pods use **pod affinity** to land on the same node
- A shared `emptyDir` with `medium: Memory` provides the tmpfs-backed MXL domain
- All pods mount this volume at `/domain`

## Infrastructure Implications

- The EFA-enabled node group and cluster placement group remain valuable for **future** Fabric API adoption. When the Fabric API ships, workloads can be distributed across nodes with EFA providing the RDMA transport.
- For now, the single-node colocation means minimum node count can stay at 1 (for the MXL workload itself).
- The `emptyDir` memory-backed volume counts against the node's memory allocatable. Size it according to the expected media flow ring buffer requirements.

## Consequences

- All MXL components must run on the same node until the Fabric API is available
- Memory usage on the shared node increases (ring buffers live in RAM via tmpfs)
- When the Fabric API is released, manifests can be updated to distribute pods across EFA-connected nodes — the infrastructure is already in place
- Node sizing must account for shared memory allocation (MXL domain) plus all container resource requirements

## Future Migration Path

When the Fabric API becomes available:
1. Update container images to use Fabric API for cross-node flows
2. Remove pod affinity rules
3. Optionally add pod anti-affinity to spread across EFA nodes
4. Remove the shared `emptyDir` volume (each node manages its own MXL domain)
5. EFA interfaces and cluster placement group provide the low-latency RDMA fabric
