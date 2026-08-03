# MXL on EKS

EKS 1.35 cluster with managed node groups in a cluster placement group, designed for low-latency MXL media workloads.

## Architecture

- **Single AZ** — all nodes colocated in one Availability Zone
- **Cluster Placement Group** — minimizes inter-node latency
- **Managed Node Group** — EKS-managed lifecycle with custom launch template
- **EFA Interfaces (optional)** — high-bandwidth, low-latency networking for future Fabric API

## Project Structure

```
mxl-on-eks/
├── manifests/           # Kubernetes manifests
│   ├── mxl-media-pod.yaml    # Multi-container pod (writer + reader + viewer)
│   ├── mxl-writer.yaml       # Standalone writer deployment
│   ├── mxl-reader.yaml       # Standalone reader deployment
│   ├── mxl-viewer.yaml       # Standalone viewer (mxl2webrtc + mediamtx)
│   ├── mxl-domain-pv.yaml    # PV/PVC for shared memory
│   └── kube-deployment.yaml  # Legacy standalone deployments
├── infra/               # CDK Python infrastructure (UV-managed)
│   ├── app.py           # CDK app entry point
│   ├── stacks/          # CDK stacks
│   ├── cdkconstructs/   # Reusable CDK constructs
│   └── config/          # Environment configuration
├── docs/adr/            # Architecture Decision Records
└── README.md
```

## Prerequisites

- [UV](https://docs.astral.sh/uv/) (Python package manager)
- [AWS CDK CLI](https://docs.aws.amazon.com/cdk/latest/guide/cli.html)
- AWS credentials configured

## Getting Started

```bash
cd infra
uv sync
uv run cdk synth
uv run cdk deploy --all
```

## EFA Node Group (Optional)

The EFA-enabled node group (`c5n.9xlarge` with RDMA interfaces) is gated behind a context flag. It's intended for future use with the MXL Fabric API when cross-node memory sharing becomes available.

```bash
# Deploy with EFA nodes enabled
uv run cdk deploy --all -c efa_enabled=true

# Deploy without EFA nodes (default — cheaper, uses c6i.4xlarge)
uv run cdk deploy --all
```

### What the CDK configures automatically

- EFA interface type on the primary ENI (via launch template)
- Security group allowing all intra-group traffic (required for EFA/RDMA)
- Cluster placement group for physical node proximity
- AL2023 AMI (includes EFA driver by default)

### Post-deploy: EFA Kubernetes device plugin

Before pods can request EFA interfaces, you must install the AWS EFA device plugin DaemonSet:

```bash
helm repo add eks https://aws.github.io/eks-charts
helm repo update
helm install efa eks/aws-efa-k8s-device-plugin -n kube-system
```

Verify the plugin is running and EFA resources are advertised:

```bash
kubectl get daemonset -n kube-system efa-aws-efa-k8s-device-plugin
kubectl get nodes -o=custom-columns='NAME:.metadata.name,EFA:.status.allocatable.vpc\.amazonaws\.com/efa'
```

This exposes `vpc.amazonaws.com/efa` as a schedulable resource. Pods request it via:

```yaml
resources:
  limits:
    vpc.amazonaws.com/efa: 1
```

### Node group labels

| Node Group | Label | Use |
|------------|-------|-----|
| Standard (`c6i.4xlarge`) | `node.kubernetes.io/workload: mxl` | MXL Flow API (shared memory, same node) |
| EFA (`c5n.9xlarge`) | `node.kubernetes.io/efa: true` | MXL Fabric API (cross-node RDMA) |

Both node groups can run in parallel on the same cluster. Use `nodeSelector` in your manifests to target the appropriate group.

## Stacks

| Stack | Description |
|-------|-------------|
| `NetworkStack` | VPC with subnets in two AZs (EKS requirement), NAT gateway in primary AZ |
| `EksClusterStack` | EKS 1.35 cluster with OIDC provider |
| `StandardNodegroupStack` | Managed node group with cluster placement group (c6i.4xlarge) |
| `NodegroupStack` | EFA-enabled managed node group (c5n.9xlarge) — opt-in via `-c efa_enabled=true` |

## Deployment Options

There are two ways to deploy MXL workloads: a single multi-container pod, or standalone deployments with individual pods communicating over host shared memory.

### Option 1: Multi-Container Pod (All-in-One)

The MXL media pod bundles writer, reader, mxl2webrtc, and mediamtx in a single pod with an in-memory `emptyDir` volume. Simplest to deploy but less flexible.

```bash
kubectl apply -f manifests/mxl-media-pod.yaml
kubectl port-forward -n mxl svc/mxl-media-pod 8888:8888
```

Then open http://localhost:8888/mxl2webrtc in your browser.

### Option 2: Standalone Deployments (Recommended)

Individual pods for writer, reader, and viewer, communicating over the host's `/dev/shm` shared memory. This allows independent scaling, upgrades, and lifecycle management.

#### Deploy

```bash
kubectl create namespace mxl --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f manifests/mxl-writer.yaml
kubectl apply -f manifests/mxl-reader.yaml
kubectl apply -f manifests/mxl-viewer.yaml
```

#### How It Works

All pods mount the host's `/dev/shm` at `/domain` and use `hostIPC: true` to share POSIX shared memory segments. Pod affinity ensures all pods land on the same node.

```
Writer (mxl-gst-testsrc)
  → Host /dev/shm (mounted at /domain)
    → Reader (mxl-info, monitors flows)
    → Viewer pod:
        → mxl2webrtc (reads MXL flows, encodes H264+Opus, publishes via WHIP)
          → mediamtx (receives stream, serves over HLS/WebRTC/RTSP)
            → Your Browser (HLS player at /mxl2webrtc)
```

The viewer pod includes a `pipeline-trigger` sidecar that automatically:
1. Waits for the mxl2webrtc API to be ready
2. Scans the domain for available flows
3. Starts the encoding pipeline with detected video and audio flows

#### View the Stream

```bash
kubectl port-forward -n mxl svc/mxl-viewer 8888:8888
```

Then open http://localhost:8888/mxl2webrtc in your browser.

#### Verify Shared Memory

```bash
# Check the reader can see writer flows
kubectl exec -n mxl deployment/reader-media-function -- /app/mxl-info -d /domain -l

# Check pipeline status
kubectl exec -n mxl deployment/mxl-viewer -c mxl2webrtc -- curl -s http://localhost:9600/pipeline/status
```

### MXL2WebRTC API

The mxl2webrtc container exposes a Swagger API for domain scanning and pipeline control:

```bash
# Standalone viewer
kubectl port-forward -n mxl svc/mxl-viewer 9601:9600

# Multi-container pod
kubectl port-forward -n mxl svc/mxl-media-pod 9601:9600
```

Then open http://localhost:9601/docs for the API explorer.

## Fabric API Readiness (Future)

The EFA node group is infrastructure prep for the MXL Fabric API, which will enable cross-node shared memory via RDMA. The following items may be required depending on the Fabric API's final requirements:

| Item | Why | Status |
|------|-----|--------|
| Hugepages | RDMA libraries often require hugepages for pinned memory buffers | Not configured — may need `kubelet` args or a DaemonSet to allocate them |
| Increased `/dev/shm` size | Cross-node shared memory may need larger buffers | Default is 64MB in containers; may need explicit `sizeLimit` |
| Multiple EFA interfaces | `c5n.9xlarge` only supports 1 EFA interface; Fabric API may need more bandwidth | Would require larger instances (`c5n.18xlarge` = 4 EFA, `p5.48xlarge` = 32) |
| GDR (GPUDirect RDMA) | Not relevant unless MXL uses GPU buffers | N/A for this use case |
| `ibverbs` / `rdma-core` in container images | MXL Fabric containers need RDMA userspace libraries | Up to the MXL container images |
| Pod security adjustments | RDMA may need `IPC_LOCK` capability or privileged mode | Add `securityContext.capabilities.add: ["IPC_LOCK"]` |
| Network tuning | MTU 9001 (jumbo frames) for EFA performance | VPC default in AWS, should already be set |

The biggest unknown is what the Fabric API will actually require at the pod level — whether it needs privileged access, specific device mounts (`/dev/infiniband/*`), or custom networking config. That will become clear when the API is available.
