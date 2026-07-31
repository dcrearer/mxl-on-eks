# ADR-003: Use hostPath /dev/shm for MXL Domain Shared Memory

## Status

Accepted

## Date

2026-07-30

## Context

MXL's Flow API requires all communicating media functions (writer, reader, VNC) to access the same memory-mapped files in a tmpfs-backed directory (the "MXL domain"). In Kubernetes, pods each get isolated filesystem namespaces, so a mechanism is needed to share a common tmpfs region.

Three options were evaluated:

### Option 1: `emptyDir` with `medium: Memory`

Each pod gets its own independent tmpfs-backed volume. Even with pod affinity ensuring colocation, each pod's `emptyDir` is a **separate** tmpfs mount — pods cannot see each other's memory-mapped files. This does not satisfy MXL's shared memory requirement.

### Option 2: Multi-container Pod (sidecar pattern)

All MXL functions (writer, reader, VNC) run as containers within a single Pod, sharing volumes. This works but couples container lifecycles — a crash in one container triggers a full pod restart, disrupting all media functions.

### Option 3: `hostPath` pointing to `/dev/shm/mxl`

All pods mount the same host path (`/dev/shm/mxl`) which is backed by the node's shared memory (tmpfs). Each pod is independent but accesses the same physical memory region. Zero-copy, zero-overhead, independent lifecycles.

## Decision

Use `hostPath` with `path: /dev/shm/mxl` and `type: DirectoryOrCreate` for the MXL domain volume.

**Rationale:**

- **Performance**: Direct access to the node's tmpfs — identical performance to bare-metal shared memory. No copies, no intermediaries.
- **MXL compatibility**: The MXL architecture explicitly states "The memory mapping model used by MXL does not require a shared IPC or process namespace", confirming that independent pods sharing a filesystem path is a supported pattern.
- **Independent lifecycles**: Writer, reader, and VNC are separate Deployments. A VNC crash does not disrupt the media pipeline.
- **Precedent**: The upstream MXL Docker Compose examples use the same pattern — a bind mount to `/dev/shm/mxl` shared across containers.

## Implementation

```yaml
volumes:
  - name: mxl-domain
    hostPath:
      path: /dev/shm/mxl
      type: DirectoryOrCreate
```

Writer mounts read-write:
```yaml
volumeMounts:
  - name: mxl-domain
    mountPath: /domain
```

Reader and VNC mount read-only:
```yaml
volumeMounts:
  - name: mxl-domain
    mountPath: /domain
    readOnly: true
```

## Consequences

- **Security**: `hostPath` volumes bypass Kubernetes storage isolation. Pods can access any data written to `/dev/shm/mxl` on the node. Mitigated by restricting the MXL namespace with RBAC and PodSecurity policies.
- **Node dependency**: The MXL domain exists only in node RAM. If the node is replaced, the domain is lost. This is acceptable — MXL flows are real-time transient data, not persistent state.
- **Pod affinity still required**: All MXL pods must land on the same node to access the same `/dev/shm/mxl`. Pod affinity rules enforce this.
- **Memory accounting**: `/dev/shm` usage counts against the node's available memory but is not tracked by container cgroup limits. Node sizing must account for this.
- **PodSecurity**: Clusters with restricted PodSecurity standards may block `hostPath` mounts. The MXL namespace needs at least `baseline` or a policy exception.

## Alternatives Rejected

| Alternative | Reason |
|-------------|--------|
| `emptyDir` with `medium: Memory` | Each pod gets its own isolated tmpfs — pods cannot share memory |
| Multi-container Pod | Couples lifecycles; one crash kills all media functions |
| PersistentVolume (Longhorn/EBS) | Disk-backed, not memory-backed; adds latency incompatible with real-time media |
| CSI driver for shared memory | Over-engineered for this use case; no mature option exists |
