# Use the container boundary for network-enabled Codex agents

Codex agents for `ros1-otel` will run inside the isolated agent dev container with network access to the observability stack. The Docker container and its single mounted workspace are the security boundary, because the Telemetry Slice verification loop must query Jaeger, Prometheus, Loki, Grafana, and the OpenTelemetry Collector over the shared Docker network. Agents should avoid Codex execution modes that disable network access when running the telemetry verification loop.
