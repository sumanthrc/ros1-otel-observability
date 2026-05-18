# Send replay logs to collector with OTLP

The plain rosbag telemetry replayer will send structured logs to the OpenTelemetry Collector with OTLP and the collector will route them to Loki. This supersedes the ROS-node log tailing approach for the replay pipeline because the replayer no longer requires `roscore`; concise JSON stdout logs may remain for operator visibility, but OTLP logs are the authoritative Loki path.
