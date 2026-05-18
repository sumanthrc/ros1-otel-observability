# Run rosbag replayer without ROS master

The rosbag telemetry replayer will run as a ROS 1-compatible CLI that reads bag files and exports OpenTelemetry without requiring `roscore` or ROS topic publication. This diverges from the earlier ROS-node verification shape, but it fits the testing-phase rosbag workflow and keeps live-topic telemetry as the place where indefinitely running ROS nodes and a ROS master matter.
