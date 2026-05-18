# Use focused rosbag replay metric names

The rosbag telemetry pipeline will use focused metric names: `rosbag_replay_messages_total`, `rosbag_replay_failures_total`, `rosbag_replay_duration_seconds`, and `rosbag_replay_processing_latency_seconds`. These names match the replayer product model and avoid carrying forward the old publisher/subscriber bag-topic telemetry naming from the demo slice.
