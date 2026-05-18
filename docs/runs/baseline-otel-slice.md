# Historical Baseline Telemetry Slice Run

Date: 2026-05-15

RUN_ID:

```text
baseline-1778870485
```

Historical command:

```text
The original baseline used the pre-replay telemetry slice verifier.
```

Result:

```text
Sandbox checks passed.
Telemetry Slice verified for run_id=baseline-1778870485
```

What passed:

- Catkin build completed for all four packages.
- `roscore` started inside the isolated ROS 1 Telemetry Workspace.
- The legacy service, topic, and action demo flow emitted telemetry.
- Jaeger contained a trace for `run_id=baseline-1778870485`.
- Loki contained a ROS log for `run_id=baseline-1778870485`.
- Prometheus contained demo-flow metrics.
- Grafana health check passed.

This page is retained only as a historical run note. The current runtime verification path is the bounded Verification Replay:

```bash
scripts/verify_bag_topic_replay.sh
```

For manual UI checks, see `docs/verification.md`.
