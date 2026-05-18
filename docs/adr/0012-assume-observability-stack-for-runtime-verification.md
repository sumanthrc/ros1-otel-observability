# Assume observability stack for runtime verification

The rosbag telemetry verification script will assume Jaeger, Loki, Prometheus, Grafana, and the OpenTelemetry Collector are already running on the shared Docker network rather than starting Docker Compose itself. This preserves the isolated agent container boundary, avoids requiring a host Docker socket or privileged container access, and keeps host-side stack startup documented separately from in-container telemetry verification.
