# Troubleshooting: mxl-fabrics-proxy Cross-Node Flow Replication

## Situation

Deploying `mxl-fabrics-proxy` on an EKS cluster with two EFA-enabled c5n.9xlarge nodes to replicate MXL uncompressed video flows from a writer on node A to a reader on node B. The proxy uses the AWS EFA-optimized Docker image (`jonasohland/mxl-fabrics-proxy:latest-efa`) with RDMA fabric transport.

**Environment:**
- Cluster: EKS (us-west-2), 2x c5n.9xlarge EFA nodes + 1x c6i.4xlarge standard node
- EFA device plugin: `aws-efa-k8s-device-plugin` v0.5.30
- Proxy image: `jonasohland/mxl-fabrics-proxy:latest-efa`
- Writer image: `ghcr.io/cbcrc/mxl-writer:latest`
- Kubernetes resource: `vpc.amazonaws.com/efa: 1` per proxy pod

---

## Task

Establish end-to-end cross-node MXL flow replication:
1. Writer produces flows on EFA node A → publisher proxy exposes them
2. Subscriber proxy on EFA node B subscribes and materializes flows locally
3. Reader on EFA node B consumes the replicated flows from shared memory

---

## Actions & Issues Encountered

### Issue 1: Permission Denied — `/dev/shm/mxl` directory creation

**Symptom:**
```
mkdtemp failed for path '/dev/shm/mxl' (errno 13: Permission denied)
Failed to create flow writer: filesystem error: Could not create temporary directory
```

**Root Cause:** Init container created `/dev/shm/mxl` as root with default permissions (`755`). The proxy container runs as user `mxl:mxl` (set in the Dockerfile) and cannot create temporary directories inside it.

**Fix:** Changed init container command from:
```
mkdir -p /dev/shm/mxl
```
to:
```
mkdir -p /dev/shm/mxl && chmod 1777 /dev/shm/mxl
```

The `1777` permission (sticky bit + world-writable, same as `/tmp`) allows any user to create files.

---

### Issue 2: EFA Provider — `fi_getinfo` returns empty list

**Symptom:**
```
fi_getinfo: provider efa output empty list
Failed to set up target: Failed to get provider information: No data available, code -61
```

**Root Cause:** The AWS EFA libfabric provider uses **link-local IPv6 addresses** (`fe80::...`) as its native addressing — not IPv4. The proxy passes the node's IPv4 (`10.0.2.194`) via `--node` flag. When the worker calls `fi_getinfo()` with this IPv4 as a hint, the EFA provider cannot match it.

**Diagnostic commands:**
```bash
# Works — no address hint
fi_info -p efa                              → lists provider OK

# Fails — IPv4 doesn't match EFA's link-local addressing
fi_info -p efa -s 10.0.2.66 -d 10.0.2.194  → error -61

# Verbose output reveals EFA uses link-local
fi_info -p efa -v | grep src_addr
# → src_addr: fi_addr_efa://[fe80::476:5dff:fe23:4cf7]:0:0
```

**Fix:** Switched provider from `efa` to `tcp` in both ConfigMaps to validate the end-to-end flow. EFA addressing issue documented in ADR-009 for follow-up with the proxy maintainer.

---

### Issue 3: Permission Denied — POSIX shared memory segments

**Symptom (publisher side):**
```
Failed to create flow: Could not open shared memory segment.: Permission denied
```

**Root Cause:** The writer pod runs as root and creates POSIX shared memory objects owned by `root:root`. The proxy ran as `mxl:mxl` (Dockerfile default) and could not `shm_open()` those segments despite the filesystem files being visible.

**Diagnostic:**
```bash
ls -la /dev/shm/mxl/5fbec3b1-*.mxl-flow/
# → -rw-r--r--. 1 root root ... data
# → directories owned by root:root with 755
```

**Fix:** Added `securityContext: runAsUser: 0` to both proxy containers so the proxy worker runs as root, matching the writer's ownership of the shared memory segments.

---

### Issue 4: Audio flow worker SIGFPE crash

**Symptom (subscriber side):**
```
signal: floating point exception (core dumped)
```
Repeated in a loop for flow `b3bb5be7-9fe9-4324-a5bb-4c70e1084449` (audio/continuous flow).

**Root Cause:** The `mxl-fabrics-proxy-worker` C++ binary crashes with SIGFPE (divide-by-zero) when handling the audio (continuous) flow type. The crash occurs before the worker establishes a connection — it never writes `target-info.json` or opens a metrics socket. Likely a bug in the worker's handling of continuous flow metadata.

**Affected process:** `/usr/bin/mxl-fabrics-proxy-worker` inside pod `mxl-fabrics-proxy-subscriber`

**Status:** Not resolved. Upstream bug — to be reported on `github.com/jonasohland/mxl-fabrics-proxy`.

---

### Issue 5: Stuck rollout — hostPort conflict

**Symptom:**
```
0/3 nodes are available: 1 node(s) didn't have free ports for the requested pod ports
```

**Root Cause:** Default `RollingUpdate` strategy tries to create a new pod before killing the old one. With `hostPort: 2283`, two pods cannot coexist on the same node.

**Fix:** Changed deployment strategy to `type: Recreate` for both proxy deployments.

---

## Result

**Video flow replication: ✅ SUCCESS**

The video flow (`5fbec3b1-1b0f-417d-9059-8b94a47197ed`) is being replicated cross-node over TCP:

```bash
# Subscriber node /dev/shm/mxl shows replicated flow
ls /dev/shm/mxl/5fbec3b1-*.mxl-flow/grains/
# → data.0 (5.5MB), data.1, data.2, data.3, data.4
```

- Writer on node A (`10.0.2.194`) → Publisher proxy reads from `/dev/shm/mxl`
- Publisher proxy serves flow over TCP → Subscriber proxy on node B (`10.0.2.66`)
- Subscriber proxy writes to `/dev/shm/mxl` on node B → Reader can access

**Audio flow replication: ❌ BLOCKED**

Worker crashes with SIGFPE on continuous flow type. Upstream bug.

**EFA RDMA transport: ⏸️ DEFERRED**

TCP validates the architecture. EFA requires resolving the IPv6 addressing mismatch (ADR-009).

---

## Manifest Files Created

| File | Purpose |
|------|---------|
| `manifests/mxl-fabrics-proxy.yaml` | Two Deployments (publisher + subscriber) with Recreate strategy, hostNetwork, EFA resource, runAsUser: 0 |
| `manifests/mxl-fabrics-proxy-publisher-config.yaml` | ConfigMap: exposes `/dev/shm/mxl` domain via TCP |
| `manifests/mxl-fabrics-proxy-subscriber-config.yaml` | ConfigMap: subscribes to publisher's flows via TCP |
| `manifests/mxl-fabrics-proxy-service.yaml` | Headless Service for peer discovery |
| `manifests/mxl-writer-efa.yaml` | Writer Deployment on publisher EFA node |
| `manifests/mxl-reader-efa.yaml` | Reader Deployment on subscriber EFA node |
| `docs/adr/009-efa-provider-ipv6-addressing.md` | ADR documenting EFA addressing issue |
