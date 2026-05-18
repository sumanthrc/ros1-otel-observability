# Provision Grafana replay dashboard

The rosbag telemetry pipeline will provision a Grafana replay dashboard that shows logs from Loki, metrics from Prometheus, and traces from Jaeger, and verification will check datasource health rather than only Grafana server health. This makes Grafana part of the delivered telemetry workflow instead of a passive container in the observability stack.
