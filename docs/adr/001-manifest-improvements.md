# ADR-001: Kubernetes Manifest Improvements for EKS Deployment

## Status

Proposed

## Date

2026-07-30

## Context

The existing Kubernetes manifests (`kube-deployment.yaml`, `vnc-mxl.yaml`) were originally written for a bare-metal or static cluster with known node names. They need to be adapted for deployment on an EKS cluster with EFA-enabled managed node groups and dynamic node provisioning.

The key requirements are:
- Each deployment (writer, reader, VNC) must run on a separate node
- Workloads must target EFA-capable nodes
- Manifests must work with dynamically named EKS nodes

## Decision

We created new manifest versions (`kube-deployment-v2.yaml`, `vnc-mxl-v2.yaml`) with the following changes:

### 1. Removed `nodeName: hol1`

**Reason:** EKS nodes have dynamic names (e.g., `ip-10-0-1-42.us-west-2.compute.internal`). Hard-coded node names cause pods to remain in `Pending` state indefinitely.

**Replacement:** `nodeSelector` + `podAntiAffinity` (see below).

### 2. Added `nodeSelector` for EFA nodes

```yaml
nodeSelector:
  node.kubernetes.io/efa: "true"
```

**Reason:** The managed node group applies this label to EFA-capable nodes. This ensures workloads are scheduled only on nodes with EFA interfaces.

### 3. Added pod anti-affinity with shared label

```yaml
labels:
  mxl-component: "true"
affinity:
  podAntiAffinity:
    requiredDuringSchedulingIgnoredDuringExecution:
      - labelSelector:
          matchExpressions:
            - key: mxl-component
              operator: In
              values:
                - "true"
        topologyKey: kubernetes.io/hostname
```

**Reason:** Guarantees the scheduler places each MXL component (writer, reader, VNC) on a different node. Uses `requiredDuringScheduling` (hard constraint) rather than `preferred` (soft hint) because node isolation is a firm requirement.

**Implication:** The node group must have at least 3 nodes (`min_size >= 3`) or pods will remain `Pending`.

### 4. Added resource requests and limits

```yaml
resources:
  requests:
    cpu: "500m"
    memory: "512Mi"
  limits:
    cpu: "2"
    memory: "2Gi"
```

**Reason:** Without resource requests, pods receive `BestEffort` QoS class and are first to be evicted under memory pressure. Requests also enable the scheduler to make informed placement decisions.

### 5. Added `mxl` namespace

```yaml
apiVersion: v1
kind: Namespace
metadata:
  name: mxl
```

**Reason:** Isolates MXL workloads from the `default` namespace. Enables per-namespace RBAC, network policies, and resource quotas in the future.

### 6. Removed dead code and fixed comments

- Removed commented-out PVC definition in `vnc-mxl.yaml`
- Fixed misleading comment (`replicas: 1` described as "run 2 pods")

## Consequences

- **Minimum 3 nodes required** — hard anti-affinity with 3 deployments means 3 nodes minimum. Node group `min_size` should be updated from 2 to 3.
- **Longhorn dependency** — manifests still reference `storageClassName: longhorn`. Longhorn must be installed on the cluster before applying these manifests.
- **Resource limits are placeholder values** — the `500m`/`512Mi` requests and `2`/`2Gi` limits should be tuned based on actual workload profiling.
- **NodePort service unchanged** — `vnc-mxl` still uses `NodePort` with a fixed port (30680). Consider replacing with a LoadBalancer or Ingress for production.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| `nodeName` with known EKS node names | Node names are dynamic; breaks on node replacement or scaling |
| `preferredDuringScheduling` anti-affinity | Soft constraint allows colocation under pressure; doesn't meet requirement |
| Topology spread constraints | Valid alternative but more complex; anti-affinity is clearer for "exactly one pod per node" |
| Taints + tolerations | Overkill for this use case; useful if non-MXL workloads shared the node group |
