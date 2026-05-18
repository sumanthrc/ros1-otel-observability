# Remove unused trace metadata interface package

The rosbag telemetry refactor will remove `ros_opentelemetry_interfaces` from the active workspace because the single-process replayer does not propagate trace context through ROS messages. The trace carrier concept remains documented for future live-topic telemetry, but the generated ROS message package should not be built when no retained code uses it.
