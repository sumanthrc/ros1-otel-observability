# Baseline Telemetry Slice Run

Date: 2026-05-15

RUN_ID:

```text
baseline-1778870485
```

Command:

```bash
RUN_ID="baseline-$(date +%s)"
scripts/check_agent_sandbox.sh
RUN_ID="$RUN_ID" scripts/verify_telemetry_slice.sh
```

Result:

```text
Sandbox checks passed.
Telemetry Slice verified for run_id=baseline-1778870485
```

What passed:

- Catkin build completed for all four packages.
- `roscore` started inside the isolated ROS 1 Telemetry Workspace.
- The C++ `/telemetry_echo` service server started.
- The Python service client sent a request with `TraceMetadata`.
- Jaeger contained a trace for `run_id=baseline-1778870485` with parent/child propagation.
- Loki contained a ROS log for `run_id=baseline-1778870485`.
- Prometheus contained service request and latency metrics for `/telemetry_echo`.
- Grafana health check passed.

To reproduce:

```bash
RUN_ID="baseline-$(date +%s)" scripts/verify_telemetry_slice.sh
```

For manual UI checks, see `docs/verification.md`.
