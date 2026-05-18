# Use one trace per rosbag replay run

The rosbag telemetry pipeline will create one replay-level root span for each replayer run and one child span for each processed base status message. This keeps Jaeger organized around replay runs while preserving per-message inspection, and it avoids both ungrouped per-message traces and oversized root-only spans with all message data hidden as events.
