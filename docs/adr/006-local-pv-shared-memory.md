# ADR-006: Use Local PersistentVolume for MXL Domain Shared Memory

## Status

Accepted (supersedes ADR-003)

## Date

2026-07-30

## Context

ADR-003 chose `hostPath` volumes pointing to `/dev/shm/mxl` for MXL domain sharing between pods. In practice, this failed: each pod received an **independent tmpfs mount** rather than sharing the same filesystem. The MXL writer created flows via `mmap()` that were visible within its own pod but invisible to other pods — the flow files appeared as `(deleted)` in `/proc/maps`, indicating they existed only as open file descriptors in the writer's memory space, not on a shared filesystem.

The upstream MXL Kubernetes example explicitly uses a PersistentVolume with `nodeAffinity` to solve this exact problem.

## Decision

Replace `hostPath` volumes with a `local` type PersistentVolume backed by `/dev/shm/mxl`:

```yaml
apiVersion: v1
kind: PersistentVolume
metadata:
  name: mxl-domain-pv
spec:
  capacity:
    storage: 2Gi
  accessModes:
    - ReadWriteMany
  storageClassName: shm-local
  local:
    path: /dev/shm/mxl
  nodeAffinity:
    required:
      nodeSelectorTerms:
        - matchExpressions:
            - key: node.kubernetes.io/workload
              operator: In
              values:
                - mxl
```

All pods mount the same PVC (`mxl-domain-pvc`), ensuring they share a single filesystem view.

## Why Local PV over hostPath?

| Aspect | `hostPath` | `local` PV |
|--------|-----------|------------|
| Shared filesystem | No — each pod may get isolated mount | Yes — single bind mount shared across pods |
| Scheduling | No coordination | `WaitForFirstConsumer` ensures pod lands on correct node |
| Lifecycle | Unmanaged | Kubernetes-managed binding and reclaim |
| Production readiness | Discouraged by K8s docs for multi-pod | Recommended for node-local storage |

## Performance

Zero overhead. The `local` PV is a Kubernetes abstraction pointing to the same RAM-backed tmpfs (`/dev/shm/mxl`). The data path is:

```
Pod → PVC → PV (local) → /dev/shm/mxl → tmpfs (RAM)
```

No copies, no drivers, no network. Identical to bare-metal shared memory access.

## Node Affinity

The PV uses a label selector (`node.kubernetes.io/workload: mxl`) rather than a hardcoded hostname. This survives node replacement as long as the new node carries the same label (which it will, since the EKS managed node group applies it).

However, `/dev/shm` is ephemeral — if the node is replaced, the MXL domain is lost. This is acceptable since MXL flows are transient real-time data.

## Consequences

- All MXL pods now share a single filesystem mount for `/domain`
- `mmap()` files created by the writer are visible to reader and viewer pods
- The PV must be created before deploying workload pods
- `/dev/shm/mxl` directory must exist on the node (created via `DirectoryOrCreate` semantics in the StorageClass or an init container)
- ADR-003's `hostPath` approach is superseded
