# Treat typed base status fields as optional enrichment

Typed extraction of `exr_msgs/MobileBaseStatus` fields is optional enrichment for rosbag replay telemetry, not a core replay requirement. When message type support is unavailable or typed extraction fails but raw-safe telemetry still succeeds, the replay should report field availability in spans and the manifest without incrementing `rosbag_replay_failures_total`; that failure metric is reserved for core message processing failures.
