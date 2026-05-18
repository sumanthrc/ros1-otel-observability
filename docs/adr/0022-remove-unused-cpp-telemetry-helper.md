# Remove unused C++ telemetry helper

The rosbag telemetry refactor will remove `ros_opentelemetry_cpp` unless active retained code depends on it. The focused rosbag replayer is a pure Python pipeline, and future C++ live-topic telemetry should reintroduce C++ helper support only when there is a concrete ROS node use case.
