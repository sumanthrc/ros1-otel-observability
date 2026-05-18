# Do not fallback to misspelled base status topic

The rosbag telemetry replayer will fail when the configured base status topic does not exist instead of automatically falling back from `/status/base_status` to `/staus/base_status`. The workspace already has a safety check for missing topics, and failing fast is less ambiguous than emitting telemetry from a misspelled or unintended topic.
