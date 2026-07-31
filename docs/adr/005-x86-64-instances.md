# ADR-005: Use x86_64 Instances for Standard Node Group

## Status

Accepted

## Date

2026-07-30

## Context

The standard node group was initially configured with ARM64 (Graviton) instances (`c7g.4xlarge`) for cost efficiency. However, the MXL container images (`cbcrc/mxl-writer`, `cbcrc/mxl-reader`) from the upstream `cbcrc/mxl-hands-on` repository are built exclusively for the `linux/amd64` architecture.

When deployed on ARM64 nodes, the containers failed immediately with:

```
exec /app/mxl-gst-videotestsrc: exec format error
exec /usr/bin/watch: exec format error
```

This is a kernel-level binary format error — the x86_64 ELF binaries cannot execute on ARM64.

## Decision

Switch the standard node group from ARM64 to x86_64:
- Instance type: `c7g.4xlarge` → `c6i.4xlarge`
- AMI type: `AL2023_ARM_64_STANDARD` → `AL2023_X86_64_STANDARD`

## Rationale

- The upstream MXL images do not provide multi-arch or ARM64 builds
- Rebuilding MXL images for ARM64 is possible but out of scope for this dev deployment
- `c6i.4xlarge` provides comparable performance for this workload at a slightly higher cost than Graviton
- The EFA node group (gated, for future Fabric API) retains ARM64 (`hpc7g.16xlarge`) since custom images will be built for that use case

## Consequences

- Slightly higher cost compared to Graviton instances (~10-15%)
- Any custom images built for this cluster must target `linux/amd64`
- When ARM64 MXL images become available, the node group can be switched back to Graviton for cost savings

## Future Considerations

- Monitor the `cbcrc/mxl-hands-on` repo for multi-arch image support
- If building custom MXL images, target `linux/arm64` to leverage cheaper Graviton instances
