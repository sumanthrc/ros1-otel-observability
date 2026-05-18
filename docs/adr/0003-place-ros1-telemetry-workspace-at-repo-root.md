# Place the ROS 1 telemetry workspace at the repo root

The ROS 1 telemetry implementation will live in a separate top-level `ros1-otel/` directory under the current workspace. This keeps the native ROS 1 `catkin` workspace, Docker image, and observability runtime clearly separated from the existing ROS 2-oriented `opentelemetry/ros-opentelemetry/` project, even though the ROS package names will intentionally match across ROS 1 and ROS 2.
