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
│   ├── mxl-domain-pv.yaml    # PV/PVC for shared memory
│   └── kube-deployment.yaml  # Standalone writer/reader deployments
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

The EFA-enabled node group (`hpc7g.16xlarge` with RDMA interfaces) is gated behind a context flag. It's intended for future use with the MXL Fabric API when cross-node memory sharing becomes available.

```bash
# Deploy with EFA nodes enabled
uv run cdk deploy --all -c efa_enabled=true

# Deploy without EFA nodes (default — cheaper, uses c6i.4xlarge)
uv run cdk deploy --all
```

## Stacks

| Stack | Description |
|-------|-------------|
| `NetworkStack` | VPC with subnets in two AZs (EKS requirement), NAT gateway in primary AZ |
| `EksClusterStack` | EKS 1.35 cluster with OIDC provider |
| `StandardNodegroupStack` | Managed node group with cluster placement group (c6i.4xlarge) |
| `NodegroupStack` | EFA-enabled managed node group (hpc7g.16xlarge) — opt-in via `-c efa_enabled=true` |

## Viewing MXL Flows

The MXL media pod bundles writer, reader, mxl2webrtc, and mediamtx in a single pod with shared memory. Video and audio are viewable in your browser via HLS.

### Data Flow

```
Writer (mxl-gst-testsrc)
  → Shared Memory (/domain, tmpfs)
    → mxl2webrtc (reads MXL flows, encodes H264+Opus, publishes via WebRTC WHIP)
      → mediamtx (receives stream, serves over HLS/WebRTC/RTSP)
        → Your Browser (HLS player at /mxl2webrtc)
```

### Quick Start

```bash
# Port-forward the HLS server
kubectl port-forward -n mxl svc/mxl-media-pod 8888:8888
```

Then open http://localhost:8888/mxl2webrtc in your browser.

The `/mxl2webrtc` path in the URL is the stream name in mediamtx, not a file path.

### MXL2WebRTC API

The mxl2webrtc container also exposes a Swagger API for domain scanning and pipeline control:

```bash
kubectl port-forward -n mxl svc/mxl-media-pod 9601:9600
```

Then open http://localhost:9601/docs for the API explorer.
