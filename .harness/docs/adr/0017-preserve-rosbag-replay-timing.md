# Preserve rosbag replay timing

The rosbag telemetry replayer will preserve the original inter-message timing from the selected bag topic instead of processing messages as fast as possible. This makes the testing-phase replay better represent live topic cadence, at the cost of longer verification runs for larger bags.
