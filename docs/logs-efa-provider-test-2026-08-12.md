# EFA Provider Test Logs — 2026-08-12T02:00Z

## Test Configuration

- Provider: efa
- Publisher node: 10.0.2.194 (EFA link-local: fe80::476:5dff:fe23:4cf7)
- Subscriber node: 10.0.2.66 (EFA link-local: fe80::49b:37ff:fec8:c0b3)
- Flow subscribed: 5fbec3b1-1b0f-417d-9059-8b94a47197ed (video)

---

## fi_info Verification (from subscriber pod)

### EFA provider discovery (no address hint) — WORKS
```
$ fi_info -p efa
provider: efa
    fabric: efa-direct
    domain: rdmap0s31-rdm
    version: 204.0
    type: FI_EP_RDM
    protocol: FI_PROTO_EFA
provider: efa
    fabric: efa
    domain: rdmap0s31-rdm
    version: 204.0
    type: FI_EP_RDM
    protocol: FI_PROTO_EFA
provider: efa
    fabric: efa
    domain: rdmap0s31-dgrm
    version: 204.0
    type: FI_EP_DGRAM
    protocol: FI_PROTO_EFA
```

### IPv4 node address hint — FAILS (this is what the proxy uses)
```
$ fi_info -p efa -n "10.0.2.194"
fi_getinfo: -61 (No data available)

$ fi_info -p efa -s 10.0.2.66 -d 10.0.2.194
fi_getinfo: -61 (No data available)
```

### Link-local IPv6 node address hint — WORKS
```
$ fi_info -p efa -n "fe80::476:5dff:fe23:4cf7"
provider: efa
    fabric: efa-direct
    domain: rdmap0s31-rdm
    version: 204.0
    type: FI_EP_RDM
    protocol: FI_PROTO_EFA
provider: efa
    fabric: efa
    domain: rdmap0s31-rdm
    version: 204.0
    type: FI_EP_RDM
    protocol: FI_PROTO_EFA
provider: efa
    fabric: efa
    domain: rdmap0s31-dgrm
    version: 204.0
    type: FI_EP_DGRAM
    protocol: FI_PROTO_EFA
```

### Source-only hint — WORKS
```
$ fi_info -p efa -s "fe80::49b:37ff:fec8:c0b3"
provider: efa
    fabric: efa-direct
    ...
```

### Both source and dest link-local — FAILS
```
$ fi_info -p efa -s "fe80::49b:37ff:fec8:c0b3" -d "fe80::476:5dff:fe23:4cf7"
fi_getinfo: -61 (No data available)
```

## Conclusion

The EFA provider resolves with `-n` (node hint) using link-local IPv6, but **fails with
IPv4 addresses**. The proxy's `--node` flag passes IPv4 (from Kubernetes Downward API
`status.hostIP`), which the worker then uses as the destination hint in `fi_getinfo()`.

Notably, even link-local IPv6 fails when passed as a `-d` (destination) parameter with
`-s` (source) — suggesting `fi_getinfo` with EFA only works with the `-n` (node name)
style hint, not explicit src/dst addressing. The proxy worker likely needs to use a
different `fi_getinfo` hint pattern for EFA.

---

## Publisher Logs

```
2026-08-12T01:59:52Z INF starting proxy-version=0.0.1 mxl-version="1.1.0-dev+0 g3518992" libfabric-version=2.4
2026-08-12T01:59:52Z INF adding domain path=/dev/shm/mxl name=mxl-domain node=10.0.2.194 internal-id=E5DKu00ut88u
2026-08-12T01:59:52Z INF listening address=0.0.0.0:2283
```

Publisher is idle — no inbound subscription attempts reach it because the subscriber
worker crashes locally before establishing the fabric connection.

---

## Subscriber Logs (truncated to first cycle)

```
2026-08-12T01:59:52Z INF starting proxy-version=0.0.1 mxl-version="1.1.0-dev+0 g3518992" libfabric-version=2.4
2026-08-12T01:59:52Z INF adding domain path=/dev/shm/mxl name=mxl-domain node=10.0.2.66 internal-id=IZyDZd2JkU15
2026-08-12T01:59:52Z INF listening address=0.0.0.0:2283
2026-08-12T01:59:52Z INF in > target created flow-id=5fbec3b1-1b0f-417d-9059-8b94a47197ed local-domain=/dev/shm/mxl remote-domain=/dev/shm/mxl remote-host=10.0.2.194:2283
2026-08-12T01:59:52Z ERR in > failed to get flow definition flow-id=5fbec3b1-... error="Get \"http://10.0.2.194:2283/v1/flows/dev/shm/mxl?id=5fbec3b1-...\": dial tcp 10.0.2.194:2283: connect: connection refused"
2026-08-12T01:59:55Z INF in > restarting proxy worker flow-id=5fbec3b1-... remote-host=10.0.2.194:2283
2026-08-12T01:59:55Z WRN in.worker > fi_getinfo: provider efa output empty list flow-id=5fbec3b1-... location=libfabric:core:core:1391
2026-08-12T01:59:55Z ERR in.worker > Failed to set up target: Failed to get provider information: No data available, code -61 flow-id=5fbec3b1-... location=fabrics.cpp:43
2026-08-12T01:59:55Z ERR could not get target info error="open /tmp/mxl-fabrics-proxy-worker-.../target-info.json: no such file or directory"
2026-08-12T01:59:56Z ERR in.worker > fatal: unknown error: failed to setup target flow-id=5fbec3b1-...
[... repeats every ~4 seconds indefinitely ...]
[... every ~5th cycle: signal: aborted (core dumped) ...]
```

The pattern repeats: worker starts → fi_getinfo fails with -61 → worker aborts → Go
parent restarts worker → loop.
