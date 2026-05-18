# Use trace ID as rosbag replay correlation key

Rosbag replay runs will use the replay trace ID as the canonical correlation key across Jaeger traces, ROS logs in Loki, Prometheus metric labels, and any replay manifest. This avoids introducing a separate run identifier and makes deterministic testing queries exact across all telemetry backends; the added metric cardinality is acceptable because rosbag replay is a testing-phase pipeline, while the real live-topic use case will run indefinitely without replay-run identifiers.
