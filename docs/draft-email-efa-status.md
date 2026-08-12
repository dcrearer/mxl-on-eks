Subject: mxl-fabrics-proxy on EKS/EFA — TCP working, need help with EFA provider setup

Hi all,

We deployed mxl-fabrics-proxy on EKS with EFA-enabled nodes and have cross-node video flow replication working over TCP. However, we're hitting an issue when switching to the EFA provider and could use some guidance — we understand this has worked on EC2 before, so we suspect a configuration or environment difference on our side.

## Our Setup

- EKS (us-west-2), 2x c5n.9xlarge in a placement group
- EFA device allocated via aws-efa-k8s-device-plugin (vpc.amazonaws.com/efa: 1)
- mxl-fabrics-proxy:latest-efa (v0.0.1, reports libfabric 2.4)
- Writer: ghcr.io/cbcrc/mxl-writer:latest
- Reader: ghcr.io/cbcrc/mxl-reader:latest
- hostNetwork: true
- `--node` set to each node's private IPv4 (e.g. 10.0.2.194)
- EFA device visible: /dev/infiniband/uverbs0, RDMA device rdmap0s31
- `fi_info -p efa` (no hints) confirms EFA provider is functional inside the container

## TCP — Working

Both sides `provider: tcp`. Video flow (5 grains, ~27.7 MB) replicated cross-node into /dev/shm/mxl. Clean logs, no errors.

## EFA — Failing

Both sides `provider: efa`. Subscriber worker fails immediately:

```
WRN fi_getinfo: provider efa output empty list
ERR Failed to set up target: Failed to get provider information: No data available, code -61
```

## What We Observe

When we test `fi_info` inside the container with address hints:

```
fi_info -p efa                                     → ✓ (no hint, provider found)
fi_info -p efa -n "10.0.2.194"                     → -61 (IPv4 hint fails)
fi_info -p efa -n "fe80::476:5dff:fe23:4cf7"       → ✓ (link-local IPv6 works)
```

The EFA provider reports its source address as:
```
addr_format: FI_ADDR_EFA
src_addr: fi_addr_efa://[fe80::476:5dff:fe23:4cf7]:0:0
```

It appears that on our instances, the EFA provider doesn't resolve IPv4 addresses — only link-local IPv6. Since `--node` passes IPv4 into the worker's `fi_getinfo()` call (via .address.node in the config struct), the provider returns an empty list.

## Questions

Since this has worked on EC2 previously:

- What `--node` value was used in the working deployment? (IPv4, IPv6, 0.0.0.0, or omitted?)
- What instance type and AMI were used?
- What libfabric version was in the image? (ours reports 2.4 — could this be a version difference in how the EFA provider handles IPv4 hints?)
- Any environment variables set (FI_EFA_*, FI_PROVIDER, etc.)?

## Additional Note

We also see a SIGFPE crash in the worker when subscribing to the audio (continuous) flow. This happens with both TCP and EFA providers. Happy to provide details separately if useful.

---

Logs and full analysis in our repo. Let us know if a call would be easier to work through this.
