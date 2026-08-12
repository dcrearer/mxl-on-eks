# ADR-009: EFA Provider Uses Link-Local IPv6 Addressing — TCP Fallback Required

## Status

Active Investigation

## Date

2026-08-11

## Context

After deploying the `mxl-fabrics-proxy` on EFA-enabled c5n.9xlarge nodes, the subscriber proxy fails to establish an EFA fabric connection to the publisher with:

```
fi_getinfo: provider efa output empty list
Failed to set up target: Failed to get provider information: No data available, code -61
```

### Root Cause

The AWS EFA libfabric provider uses **link-local IPv6 addresses** (`fe80::...`) as its native addressing scheme — not the node's IPv4 address.

Evidence from `fi_info -p efa -v` on the publisher node:

```
addr_format: FI_ADDR_EFA
src_addr: fi_addr_efa://[fe80::476:5dff:fe23:4cf7]:0:0
```

The proxy passes the node's IPv4 address (`10.0.2.194`) via the `--node` flag. When the worker subprocess calls `fi_getinfo()` with this IPv4 as the source/destination hint, the EFA provider cannot match it to any available interface and returns an empty list.

Verification:

```bash
# Works — no address hint, EFA provider discovers device
fi_info -p efa                          → ✓ lists provider

# Fails — IPv4 hint doesn't match EFA's link-local addressing
fi_info -p efa -s 10.0.2.66 -d 10.0.2.194  → -61 (No data available)
```

### Environment

- Instance type: c5n.9xlarge
- EFA device: `/dev/infiniband/uverbs0` (world-readable, `crw-rw-rw-`)
- RDMA device: `rdmap0s31` (visible in `/sys/class/infiniband/`)
- libfabric version: 2.4 (AWS EFA-optimized build)
- Docker image: `jonasohland/mxl-fabrics-proxy:latest-efa`
- Container user: `mxl` (non-root)
- EFA plugin: `aws-efa-k8s-device-plugin` v0.5.30

### What Works

- EFA device is allocated to the pod (`vpc.amazonaws.com/efa: 1`)
- Device is visible inside container (`/dev/infiniband/uverbs0`)
- `fi_info -p efa` (no address hint) correctly discovers the provider
- Permission to `/dev/shm/mxl` is resolved (separate issue, fixed with `chmod 1777`)
- The proxy's HTTP control plane (port 2283) works fine
- The `--node` flag correctly resolves via Downward API

### What Fails

- The worker process passes the IPv4 node address to `fi_getinfo()` as a hint
- EFA provider only has link-local IPv6 addresses registered
- Provider returns empty list → worker crashes → proxy restarts worker in a loop

## Decision

1. **Immediate**: Switch the fabric provider to `tcp` in the proxy configuration to validate the full end-to-end flow (writer → publisher proxy → subscriber proxy → reader) works correctly over standard networking.

2. **Follow-up**: Investigate whether:
   - The `mxl-fabrics-proxy` has a configuration option to control how the worker resolves EFA addresses (separate `--node` for control vs data plane)
   - The `--node` flag should accept the link-local IPv6 address for EFA mode
   - An environment variable (`FI_EFA_IFACE`, `FI_ADDR_FORMAT`) can override the addressing
   - This is a known issue / expected behavior requiring an upstream fix

## Consequences

- **Performance**: TCP provider adds latency (~100-500μs vs ~10μs for EFA RDMA) and uses CPU for data copies. Acceptable for validation, not for production uncompressed video.
- **EFA infrastructure is not wasted**: The EFA device plugin, node group, and placement group remain in place. Once the addressing issue is resolved, switching back to `provider: efa` is a one-line config change + reload.
- **No architectural changes needed**: The manifest structure (two Deployments, ConfigMaps, headless Service) is provider-agnostic.

## Next Steps

- [ ] Test full flow with `provider: tcp`
- [ ] Open issue on `jonasohland/mxl-fabrics-proxy` regarding EFA IPv4 vs link-local addressing
- [ ] Test with `--node` set to the link-local IPv6 address
- [ ] Test with `FI_EFA_USE_DEVICE_RDMA=1` environment variable
- [ ] Check if newer proxy versions handle EFA addressing transparently

## Source Code Analysis

Source: [`src/fabrics.cpp`](https://github.com/jonasohland/mxl-fabrics-proxy/blob/main/src/fabrics.cpp)

The error `location=fabrics.cpp:43` in the logs refers to the MXL SDK's internal fabrics implementation (not this wrapper file). However, the root cause is visible in the proxy's C++ code.

### Where the address is used

When the subscriber creates an initiator (the receiving end), it calls `Instance::createInitiator()` which builds an `mxlFabricsInitiatorConfig` struct:

```cpp
// fabrics.cpp lines ~290-310
::mxlFabricsInitiatorConfig config = {
    .version = MXL_FABRICS_API_VERSION,
    .interface = {
        .version = MXL_FABRICS_API_VERSION,
        .provider = initiatorConfig.provider,       // "efa"
        .caps = {
            .version = MXL_FABRICS_API_VERSION,
            .flags = MXL_FABRICS_IFACE_CAP_REMOTE_WRITE |
                     MXL_FABRICS_IFACE_CAP_BLOCKING_OPERATIONS,
            .maxMessageSize = 0,
        },
        .address = {
            .node = initiatorConfig.node.c_str(),   // ← "10.0.2.194" (IPv4)
            .service = initiatorConfig.service.c_str(),
        },
        .attr = nullptr,
    },
    .reader = reader.raw(),
};

discreteFlowInitiator.setup(config);  // ← calls mxlFabricsInitiatorSetup
```

The same pattern applies on the publisher side in `Instance::createTarget()` (lines ~88-112).

### The call chain

```
Go proxy (--node 10.0.2.194)
  → spawns mxl-fabrics-proxy-worker with config JSON
    → C++ worker reads config: node="10.0.2.194", provider="efa"
      → Instance::createInitiator(config)
        → builds mxlFabricsInitiatorConfig { .address.node = "10.0.2.194" }
          → mxlFabricsInitiatorSetup(initiator, &config, nullptr)
            → [MXL SDK internal] fi_getinfo(hints: node="10.0.2.194", provider="efa")
              → EFA libfabric provider: "10.0.2.194 doesn't match any of my interfaces"
              → returns empty list → error -61
```

### Where the fix should go

| Layer | Fix | Effort |
|-------|-----|--------|
| Go proxy (`go/cmd/`) | Resolve node IPv4 → EFA link-local IPv6 before passing to worker config | Medium — needs platform-specific EFA address discovery |
| C++ worker | If `fi_getinfo` with address hint returns empty, retry without hint (let libfabric auto-discover) | Low — fallback logic |
| MXL SDK (`mxl/fabrics.h`) | Translate IPv4 to EFA-native addressing internally | Upstream change |
| Config | Allow `--node` to accept IPv6 link-local addresses | Workaround — but the HTTP API still needs IPv4 reachability |

The cleanest fix is in the **C++ worker**: when provider is "efa" and `fi_getinfo` returns -61 with an IPv4 hint, retry with `.node = nullptr` (no hint). This lets libfabric's EFA provider auto-discover the local interface without address matching. The remote target address is exchanged separately through the control plane (HTTP API), so the fabric only needs to find a local interface to bind to.

---

## Appendix: What is the EFA Provider?

It's neither purely AWS nor purely the application — it's a layer in between:

```
┌─────────────────────────────────────────┐
│  mxl-fabrics-proxy (application)        │  ← Jonas's proxy
├─────────────────────────────────────────┤
│  libfabric (user-space fabric library)  │  ← Open-source, maintained by OpenFabrics
├─────────────────────────────────────────┤
│  EFA provider plugin (libfabric-efa)    │  ← AWS-built plugin for libfabric
├─────────────────────────────────────────┤
│  EFA kernel driver (efa.ko)             │  ← AWS kernel module
├─────────────────────────────────────────┤
│  EFA hardware (on Nitro card)           │  ← AWS physical hardware
└─────────────────────────────────────────┘
```

- **libfabric** is an open-source library (like OpenMPI uses it) that provides a portable API for high-performance fabric communication. It supports multiple "providers" — TCP, verbs (InfiniBand), shared memory, and EFA.

- **The EFA provider** is a plugin `.so` that AWS builds and ships specifically for libfabric. It knows how to talk to the EFA hardware via the kernel driver. It's included in the AWS EFA installer and baked into the `:latest-efa` Docker image.

- **The application** (`mxl-fabrics-proxy`) calls `fi_getinfo()` from libfabric and says "I want provider=efa, connecting to this address." Libfabric then asks the EFA provider "can you handle this?" — and the EFA provider says "no" because the address is IPv4 but the EFA device only has link-local IPv6 identities.

**The disconnect:** The proxy uses the node's IPv4 (`10.0.2.194`) as the peer address because that's what makes sense for HTTP/control-plane. But the EFA provider's native addressing is link-local IPv6 — it doesn't know what `10.0.2.194` is. The proxy likely needs to either not pass an address hint for EFA (letting libfabric figure it out), or use the link-local address. This is likely something the proxy should handle internally based on the provider type.
