# ADR-007: Multi-Container Pod for MXL Video Flow Visibility

## Status

Accepted

## Date

2026-07-30

## Context

After resolving the `hostPath` isolation issue (ADR-006) with a `local` PersistentVolume, a second issue emerged: **MXL video (discrete) flows are invisible to other pods** even when sharing the same filesystem.

### Root Cause

The MXL SDK handles discrete flows (video) differently from continuous flows (audio):

- **Audio flows (continuous)**: Files remain on the filesystem — visible to all pods sharing the PV ✓
- **Video flows (discrete)**: Files are created, `mmap()`'d, then **unlinked** (`unlink()`) from the directory ✗

Evidence from `/proc/1/fd/` inside the writer pod:

```
/domain/5fbec3b1-...mxl-flow/data (deleted)
/domain/5fbec3b1-...mxl-flow/grains/data.0 (deleted)
/domain/5fbec3b1-...mxl-flow/grains/data.1 (deleted)
```

The `(deleted)` annotation means the files exist only as open file descriptors within the writer process. They have no directory entry — `ls`, `find`, and the MXL reader API (which scans for `.mxl-flow` directories) cannot discover them from another pod.

### Why Unlinking?

The open flags (`O_RDWR | O_LARGEFILE`, not `O_TMPFILE`) confirm this is an explicit `unlink()` after `open()+mmap()`. This is a deliberate SDK design choice for discrete flows — likely to ensure automatic cleanup if the writer process crashes (the kernel reclaims the memory when all file descriptors close).

### Image Difference

- `cbcrc/mxl-writer:latest` (Docker Hub): Unlinks **both** video and audio flows
- `ghcr.io/cbcrc/mxl-writer:latest` (GitHub CR): Unlinks only video flows; audio remains on filesystem

## Decision

Use a **multi-container Pod** (`mxl-media-pod.yaml`) that bundles writer, reader, mxl2webrtc, and mediamtx in a single pod with:

1. **`shareProcessNamespace: true`** — all containers can access each other's file descriptors via `/proc`
2. **`emptyDir` with `medium: Memory`** — single shared tmpfs visible to all containers within the pod
3. **All containers in one pod** — shared mount namespace means unlinked files are still accessible via the same file descriptors

### Why This Works

Within a single pod, all containers share the same volume mount instance. Even though the video flow files are unlinked from the directory, the `mmap()` mappings remain valid for all containers mounting the same `emptyDir`. The MXL reader library accesses flows through memory-mapped regions, not directory lookups, when operating within the same memory space.

## Consequences

- Writer, reader, and viewer share a pod lifecycle — a crash in one container restarts the entire pod
- The standalone `kube-deployment.yaml` (separate pods) works for **audio-only** workflows
- Video viewing requires the multi-container `mxl-media-pod.yaml`
- If a future MXL SDK release stops unlinking discrete flow files, separate pods can be used for video too
- The `local` PV approach (ADR-006) remains valid for audio-only cross-pod scenarios

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Shared PID namespace across pods | Not supported in Kubernetes — PID namespace is per-pod |
| FUSE filesystem to intercept unlink | Over-engineered; fragile |
| Patch MXL SDK to not unlink | Out of scope; upstream change needed |
| Use Docker Hub image (both flows unlinked) | Worse — no flows visible at all |
