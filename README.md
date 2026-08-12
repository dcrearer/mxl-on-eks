# MXL on EKS

EKS 1.35 cluster with managed node groups in a cluster placement group, designed for low-latency MXL media workloads with cross-node flow replication via `mxl-fabrics-proxy`.

## Architecture

- **Single AZ** — all nodes colocated in one Availability Zone
- **Cluster Placement Group** — minimizes inter-node latency
- **Managed Node Group** — EKS-managed lifecycle with custom launch template
- **EFA Interfaces** — high-bandwidth, low-latency networking for fabric transport
- **Cross-Node Replication** — `mxl-fabrics-proxy` bridges MXL flows between nodes over TCP (EFA/RDMA pending upstream fix)

## Project Structure

```
mxl-on-eks/
├── manifests/                                    # Kubernetes manifests
│   ├── mxl-writer.yaml                          # Writer on standard node
│   ├── mxl-reader.yaml                          # Reader on standard node
│   ├── mxl-viewer.yaml                          # Viewer (mxl2webrtc + mediamtx)
│   ├── mxl-writer-efa.yaml                      # Writer on EFA publisher node
│   ├── mxl-reader-efa.yaml                      # Reader on EFA subscriber node
│   ├── mxl-fabrics-proxy.yaml                   # Publisher + Subscriber Deployments
│   ├── mxl-fabrics-proxy-publisher-config.yaml  # Publisher proxy ConfigMap
│   ├── mxl-fabrics-proxy-subscriber-config.yaml # Subscriber proxy ConfigMap
│   └── mxl-fabrics-proxy-service.yaml           # Headless Service for discovery
├── infra/               # CDK Python infrastructure (UV-managed)
│   ├── app.py           # CDK app entry point
│   ├── stacks/          # CDK stacks
│   ├── cdkconstructs/   # Reusable CDK constructs
│   └── config/          # Environment configuration
├── docs/                # Documentation
│   ├── adr/             # Architecture Decision Records
│   ├── architecture-cross-node-replication.md
│   ├── troubleshooting-fabrics-proxy.md
│   └── logs-*.md        # Test logs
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
uv run cdk deploy --all -c efa_enabled=true
```

## Node Groups

| Node Group | Instance | Label | Purpose |
|------------|----------|-------|---------|
| Standard | `c6i.4xlarge` | `node.kubernetes.io/workload: mxl` | MXL Flow API (shared memory, same node) |
| EFA | `c6i.32xlarge` | `node.kubernetes.io/efa: true` | Cross-node fabric transport |

The EFA node group is gated behind a context flag:

```bash
# Deploy with EFA nodes
uv run cdk deploy --all -c efa_enabled=true

# Deploy without EFA nodes (default)
uv run cdk deploy --all
```

### Post-deploy: EFA Kubernetes Device Plugin

```bash
helm repo add eks https://aws.github.io/eks-charts
helm repo update
helm install efa eks/aws-efa-k8s-device-plugin -n kube-system \
  --set-string nodeSelector."node\.kubernetes\.io/efa"=true
```

Verify:

```bash
kubectl get daemonset -n kube-system efa-aws-efa-k8s-device-plugin
kubectl get nodes -o=custom-columns='NAME:.metadata.name,EFA:.status.allocatable.vpc\.amazonaws\.com/efa'
```

### Post-deploy: Label EFA Nodes for Proxy Roles

```bash
kubectl label node <publisher-node> mxl-fabrics-proxy/role=publisher
kubectl label node <subscriber-node> mxl-fabrics-proxy/role=subscriber
```

## Cross-Node Flow Replication (mxl-fabrics-proxy)

The `mxl-fabrics-proxy` enables MXL flows to be transferred between hosts. A publisher proxy on the writer's node exposes flows, and a subscriber proxy on the reader's node pulls them into local shared memory.

```
Node A (publisher)                          Node B (subscriber)
┌──────────────────────┐                    ┌──────────────────────┐
│ writer → /dev/shm/mxl│──► proxy ──TCP──►  │proxy → /dev/shm/mxl  │──► reader
└──────────────────────┘                    └──────────────────────┘
```

### Deploy the Proxy

```bash
kubectl create namespace mxl --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f manifests/mxl-fabrics-proxy-publisher-config.yaml
kubectl apply -f manifests/mxl-fabrics-proxy-subscriber-config.yaml
kubectl apply -f manifests/mxl-fabrics-proxy-service.yaml
kubectl apply -f manifests/mxl-fabrics-proxy.yaml
kubectl apply -f manifests/mxl-writer-efa.yaml
kubectl apply -f manifests/mxl-reader-efa.yaml
```

### Configure Subscriptions

After the writer is producing flows, update the subscriber ConfigMap with:
1. The publisher node's IP (from `kubectl get pod -n mxl -l mxl-fabrics-proxy/role=publisher -o jsonpath='{.items[0].status.hostIP}'`)
2. The flow ID(s) from the writer (from `kubectl exec -n mxl deploy/writer-media-function-efa -- ls /domain/`)

Then apply and restart:

```bash
kubectl apply -f manifests/mxl-fabrics-proxy-subscriber-config.yaml
kubectl rollout restart deployment/mxl-fabrics-proxy-subscriber -n mxl
```

### Current Status

| Transport | Status | Notes |
|-----------|--------|-------|
| TCP | ✅ Working | Video flows replicate cross-node (~27.7 MB/flow) |
| EFA/RDMA | ❌ Blocked | `fi_getinfo` fails with IPv4 address hint — see ADR-009 |

## Single-Node Deployment (Standard Node Group)

The original deployment runs writer, reader, and viewer on the same standard node using `/dev/shm` shared memory.

### Deploy

```bash
kubectl create namespace mxl --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f manifests/mxl-writer.yaml
kubectl apply -f manifests/mxl-reader.yaml
kubectl apply -f manifests/mxl-viewer.yaml
```

### View the Stream

```bash
kubectl port-forward -n mxl svc/mxl-viewer 8888:8888
```

Then open http://localhost:8888/mxl2webrtc in your browser.

### Verify Shared Memory

```bash
kubectl exec -n mxl deployment/reader-media-function -- /app/mxl-info -d /domain -l
kubectl exec -n mxl deployment/mxl-viewer -c mxl2webrtc -- curl -s http://localhost:9600/pipeline/status
```

## Stacks

| Stack | Description |
|-------|-------------|
| `NetworkStack` | VPC with subnets in two AZs (EKS requirement), NAT gateway in primary AZ |
| `EksClusterStack` | EKS 1.35 cluster with OIDC provider |
| `StandardNodegroupStack` | Managed node group with cluster placement group (`c6i.4xlarge`) |
| `NodegroupStack` | EFA-enabled managed node group (`c6i.32xlarge`) — opt-in via `-c efa_enabled=true` |

## Architecture Decision Records

| ADR | Topic |
|-----|-------|
| 001 | Kubernetes manifest improvements for EKS |
| 002 | MXL shared memory colocation (Fabric API not yet available) |
| 003 | Use hostPath /dev/shm for MXL domain (superseded by 006) |
| 004 | Drop persistent storage |
| 005 | Use x86_64 instances (MXL images are amd64 only) |
| 006 | Use local PersistentVolume for MXL domain |
| 007 | Multi-container pod for video flow visibility |
| 008 | Scaling roadmap for broadcast production |
| 009 | EFA provider IPv6 addressing issue |

## Known Issues

1. **EFA provider addressing** — The `mxl-fabrics-proxy` worker passes IPv4 to `fi_getinfo()` as the address hint. The EFA libfabric provider only resolves link-local IPv6 addresses. Tracked in ADR-009.

2. **Audio flow SIGFPE** — The proxy worker crashes with a floating point exception when handling continuous (audio) flows. This occurs with both TCP and EFA providers.

3. **Deployment strategy** — Proxy deployments use `strategy: Recreate` because `hostPort: 2283` prevents rolling updates (two pods can't bind the same port on the same node).
