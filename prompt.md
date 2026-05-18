Refactor the existing ros1-otel codebase into a focused ROS 1 rosbag telemetry replayer.

Goal:
Remove the current test/demo-oriented implementation and replace it with production-oriented code that reads a ROS 1 bag file, extracts messages from the base status topic, instruments each message, and exports telemetry to the existing observability stack: Jaeger for traces, Loki for logs, Prometheus for metrics, and Grafana for dashboards.

Important topic detail:
The intended topic is `/status/base_status`. If the bag actually contains `/staus/base_status`, detect and use that exact topic, but make the topic configurable through an environment variable or CLI flag.

Inputs:
- Default bag file: `exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag`
- Default topic: `/status/base_status`
- Existing observability stack and Docker compose files should be reused, not replaced.

Required behavior:
1. Provide a runnable ROS 1 node or CLI entrypoint that opens the rosbag file and iterates messages from the configured base status topic.
2. For each message, emit an OpenTelemetry trace span representing the message processing event.
3. Attach useful span attributes, including bag path, topic name, message timestamp, replay sequence number, ROS message type, and any safely extractable base status fields.
4. Emit structured logs for each processed message, correlated with the active trace/span ID so they can be queried in Loki.
5. Emit Prometheus-compatible metrics, including total messages processed, processing failures, replay duration, and per-message processing latency.
6. Export traces, metrics, and logs through the existing OpenTelemetry Collector configuration.
7. Keep Grafana, Jaeger, Loki, Prometheus, and the OpenTelemetry Collector integration working through the existing observability stack.
8. Add or update documentation showing how to run the rosbag telemetry pipeline end to end.

Refactor/removal requirements:
- Remove obsolete test/demo/sample code that is not needed for the rosbag telemetry pipeline.
- Remove generated build artifacts, caches, and stale logs from the working tree if they are currently tracked or part of the codebase.
- Preserve only the code, config, scripts, and docs required to run and observe the rosbag base status telemetry pipeline.
- Do not delete the actual rosbag input file or observability stack config unless replacing it with an equivalent working version.

Verification requirement:
Even though test/demo code should be removed, keep one deterministic runtime verification script that proves the real pipeline works. It should:
1. Start or assume the observability stack is available.
2. Run the rosbag base status telemetry pipeline against the default bag.
3. Query Jaeger for emitted spans.
4. Query Loki for correlated logs.
5. Query Prometheus for emitted metrics.
6. Return non-zero if any telemetry signal is missing.

Success criteria:
- A fresh agent can run one documented command and process the rosbag topic.
- Jaeger shows spans for base status messages.
- Loki contains logs correlated with trace/span IDs.
- Prometheus exposes message count, error count, replay duration, and processing latency metrics.
- Grafana can visualize the emitted telemetry using the existing datasource setup.
- The repository no longer contains unrelated test/demo implementation code.
