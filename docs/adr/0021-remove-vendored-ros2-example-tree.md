# Remove vendored ROS 2 example tree

The active ROS 1 telemetry workspace will remove the vendored `ros2-otel-example-setup/` tree and keep only `docs/reference/ros2-opentelemetry-notes.md` as the carry-forward reference. This avoids confusing future agents with executable ROS 2 sample code in the isolated ROS 1 workspace while preserving the stable design ideas that should inform the native implementation.
