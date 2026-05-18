# Export ROS 1 telemetry through the OpenTelemetry Collector

ROS 1 nodes will export telemetry to an OpenTelemetry Collector rather than directly coupling node libraries to Jaeger, Prometheus, Loki, or Grafana. The collector will own backend-specific routing so the ROS 1 packages can keep a stable OpenTelemetry-facing API while the observability stack maps traces to Jaeger, metrics to Prometheus-compatible ingestion, and logs to Loki. App-level ROS metrics will also go through the collector instead of exposing one Prometheus scrape endpoint per node.
