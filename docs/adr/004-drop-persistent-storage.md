# ADR-004: Drop Persistent Storage for MXL Workloads

## Status

Accepted

## Date

2026-07-30

## Context

The original manifests included a Longhorn-backed PersistentVolumeClaim (`mxl-longhorn-pvc`) mounted at `/domain` for MXL media exchange. This was inherited from the `cbcrc/mxl-hands-on` lab which ran on bare-metal K3s clusters with Longhorn pre-installed.

In our EKS deployment:
- Longhorn is not installed and would require additional setup (DaemonSet, iSCSI, etc.)
- MXL's Flow API operates on **tmpfs-backed shared memory** (`/dev/shm`), not persistent disk
- MXL flows are real-time, transient ring buffers — they are not meant to survive pod restarts
- All media exchange happens through the `hostPath: /dev/shm/mxl` volume (ADR-003)

## Decision

Remove the PersistentVolumeClaim and all persistent storage volume mounts from the MXL manifests. The only shared volume needed is the `hostPath` to `/dev/shm/mxl`.

If persistent storage is needed in the future (e.g., for recording media, logs, or checkpoints), it can be re-introduced with an appropriate CSI driver (EBS for `ReadWriteOnce`, EFS for `ReadWriteMany`).

## Consequences

- No dependency on Longhorn or any CSI driver for the MXL workload
- Simpler deployment — fewer moving parts
- Media data does not survive node termination or pod restarts (acceptable for real-time flows)
- If recording/archival is needed later, a storage solution must be added back
