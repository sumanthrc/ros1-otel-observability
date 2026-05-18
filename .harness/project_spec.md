# ros1-otel Project Spec

Status: approved for autonomous harness initialization.

## Goals

Refactor `ros1-otel` into a focused ROS 1 rosbag telemetry replayer. The system reads a configured base status topic from a ROS 1 bag file and emits correlated telemetry to the existing observability stack: OpenTelemetry Collector, Jaeger, Loki, Prometheus, and Grafana.

The production target is a single rosbag replay pipeline that can be run by a fresh agent or developer with one documented command. It should preserve replay timing, create one replay-level trace with per-message child spans, emit structured correlated logs, publish Prometheus-compatible replay metrics, and write a replay manifest that ties backend queries to the replay trace ID.

## Non-goals

- Do not keep obsolete ROS service, topic, action, or sample demo flows that are unrelated to the rosbag replay target.
- Do not port or execute the vendored ROS 2 example tree. Keep only stable ROS 2 design notes as reference documentation.
- Do not require `roscore` for the rosbag telemetry replayer.
- Do not republish base status messages back into ROS by default.
- Do not emit raw full message payloads as telemetry attributes or logs.
- Do not use a separate run ID when the replay trace ID can be the canonical correlation key.
- Do not automatically fall back from `/status/base_status` to `/staus/base_status`. The topic is configurable, but the configured topic must exist or the run fails.
- Do not treat Grafana verification as only datasource health; Grafana should expose a replay dashboard backed by the telemetry signals.

## Primary User Flows

1. A developer starts the existing observability stack and runs the rosbag telemetry replayer against the default bag.
2. The replayer validates the configured bag path and base status topic before emitting telemetry.
3. The replayer processes selected base status messages while preserving original inter-message timing.
4. The replayer emits one replay root span and per-message child spans with useful attributes.
5. The replayer emits structured JSON logs with active trace and span identifiers.
6. The replayer exposes or exports replay metrics for Prometheus, including message count, error count, replay duration, and per-message processing latency.
7. A verification script runs a bounded replay and queries Jaeger, Loki, Prometheus, and Grafana to prove the telemetry is present and correlated.

## Tech Constraints

- Target runtime is the existing ROS 1 Noetic container workspace.
- The replayer should be invoked as a plain executable or CLI entrypoint, not only through `rosrun`.
- The default bag file is `exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag`.
- The default topic is `/status/base_status`.
- Bag path, topic, bounded verification replay settings, and exporter endpoints must be configurable by CLI flags or environment variables.
- Reuse the existing Docker Compose observability stack and OpenTelemetry Collector configuration unless a targeted update is required.
- Keep one deterministic runtime verification script as the main feedback loop for coding and QA agents.

## Data Model

- **Replay Configuration**: bag path, topic name, optional message limit, replay timing mode, collector/exporter endpoints, metrics endpoint, and manifest output path.
- **Replay Run**: one invocation of the rosbag telemetry replayer, identified by the replay trace ID.
- **Replay Message Event**: one processed base status message with sequence number, bag timestamp, ROS message type, processing latency, and safely extractable scalar base status fields.
- **Replay Manifest**: structured summary of one replay, including replay trace ID, bag path, topic, message counts, failure counts, timing summary, and backend query hints.
- **Replay Metrics**: counters and histograms/gauges for processed messages, failures, duration, and per-message processing latency.
- **Correlated Replay Log**: structured log entry containing trace ID and span ID for lookup in Loki.

## External Dependencies

- ROS 1 Noetic and Python ROS bag-reading support.
- OpenTelemetry Python SDK/exporters or equivalent existing workspace telemetry helpers.
- Existing OpenTelemetry Collector service.
- Existing Jaeger, Loki, Prometheus, and Grafana services on the shared Docker network.
- Existing `docs/reference/ros2-opentelemetry-notes.md` for stable design ideas only.

## Success Criteria

- A fresh agent can run one documented command and process the configured base status topic from the default bag.
- Jaeger shows a replay trace with a root span and child spans for base status messages.
- Loki contains correlated replay logs with trace and span identifiers.
- Prometheus exposes focused replay metrics for processed messages, failures, replay duration, and processing latency.
- Grafana includes a replay dashboard using the existing datasources.
- The deterministic verification script returns non-zero when any required telemetry signal is missing.
- Obsolete demo/sample implementation code and generated artifacts are removed from the active codebase.

## Out of Scope for v1

- Live indefinite ROS topic telemetry outside the rosbag replay flow.
- Automatic instrumentation of every ROS callback.
- Full payload export or schema-specific enrichment beyond safe scalar base status fields.
- Distributed trace propagation across multiple live ROS nodes.
- Authentication, multi-tenant deployment, or cloud-hosted observability.

## Harness Configuration

- Feature count target: 40
- Interactive observability: fully unattended harness run after this approved spec
- Wall-clock budget: 8 hours
- Dollar budget: 100 USD
- Supplementary docs: none beyond `CONTEXT.md`, `docs/adr/`, and `docs/reference/ros2-opentelemetry-notes.md`
