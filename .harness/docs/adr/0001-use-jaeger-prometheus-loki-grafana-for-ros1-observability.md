# Use Jaeger, Prometheus, Loki, and Grafana for ROS 1 observability

The ROS 1 telemetry implementation will use Jaeger for distributed traces, Prometheus for metrics, Loki for logs, and Grafana as the unified frontend. This deliberately differs from the existing ROS 2-oriented SigNoz setup because the ROS 1 workspace is a native reimplementation with its own containerized runtime and should expose each signal through the standard tool built for that signal.
