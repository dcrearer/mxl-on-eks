# GitHub Issue: jonasohland/mxl-fabrics-proxy

## Title

EFA provider fails with `fi_getinfo: -61` when `--node` is an IPv4 address

## Body

### Description

When running `mxl-fabrics-proxy:latest-efa` with `provider: efa` and `--node` set to the host's IPv4 address, the worker process fails to set up the fabric target/initiator. The EFA libfabric provider cannot resolve IPv4 addresses — it only recognizes link-local IPv6 (`fe80::`) addressing.

The proxy works correctly with `provider: tcp` using the same `--node` value.

### Error

```
WRN in.worker > fi_getinfo: provider efa output empty list  location=libfabric:core:core:1391
ERR in.worker > Failed to set up target: Failed to get provider information: No data available, code -61  location=fabrics.cpp:43
ERR in.worker > fatal: unknown error: failed to setup target
```

### Reproduction

```yaml
# config.yaml
defaults:
  provider: efa

domains:
  mxl-domain:
    url: mxl:///dev/shm/mxl

remotes:
  publisher:
    endpoint: 10.0.2.85:2283
    provider: efa
    domains:
      mxl-domain: /dev/shm/mxl

subscriptions:
  mxl-domain:
    - remote: publisher/mxl-domain
      id: "5fbec3b1-1b0f-417d-9059-8b94a47197ed"
```

```bash
mxl-fabrics-proxy --node 10.0.2.85 --config config.yaml --listen 0.0.0.0:2283
```

### Verification (inside the container)

```bash
# EFA provider is functional
$ fi_info -p efa
provider: efa
    fabric: efa-direct
    domain: rdmap0s31-rdm
    ...

# IPv4 hint fails (this is what the worker does)
$ fi_info -p efa -n "10.0.2.85"
fi_getinfo: -61 (No data available)

# Link-local IPv6 hint works
$ fi_info -p efa -n "fe80::476:5dff:fe23:4cf7"
provider: efa
    fabric: efa-direct
    domain: rdmap0s31-rdm
    ...

# RDMA capability is available (c6i.32xlarge, Nitro v4)
$ fi_info -p efa -c FI_RMA
provider: efa
    fabric: efa-direct
    ...
```

The EFA provider reports its address as:
```
addr_format: FI_ADDR_EFA
src_addr: fi_addr_efa://[fe80::476:5dff:fe23:4cf7]:0:0
```

### Code Path

In `src/fabrics.cpp`, `Instance::createInitiator()` and `Instance::createTarget()` pass the `--node` value directly as `.address.node`:

```cpp
.address = {
    .node = initiatorConfig.node.c_str(),   // "10.0.2.85" from --node
    .service = initiatorConfig.service.c_str(),
},
```

The MXL SDK then uses this as the `fi_getinfo()` hint. When provider is EFA and the hint is IPv4, the provider returns an empty list.

### Environment

- Image: `jonasohland/mxl-fabrics-proxy:latest-efa`
- Proxy version: 0.0.1
- MXL version: 1.1.0-dev+0 g3518992
- libfabric version: 2.4
- Instance types tested: c5n.9xlarge (Nitro v3), c6i.32xlarge (Nitro v4)
- Platform: EKS (Kubernetes), `hostNetwork: true`, EFA device allocated via `vpc.amazonaws.com/efa: 1`
- EFA device: `/dev/infiniband/uverbs0`, RDMA device `rdmap0s31`
- OS: Amazon Linux 2023

### Questions

- Is there a way to configure the proxy so the `--node` address is only used for the HTTP control plane and not passed to `fi_getinfo()`?
- Has this worked on EC2 previously with a different `--node` value or libfabric version?
- Would passing `--node` with the link-local IPv6 address be expected to work (given the HTTP API also uses this value)?

### Workaround

Using `provider: tcp` works end-to-end. All flows replicate correctly cross-node over TCP.
