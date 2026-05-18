# Own rosbag replayer in focused catkin package

The rosbag telemetry replayer will live in a focused catkin package named `ros_opentelemetry_bag_replayer` rather than in `ros_opentelemetry_examples` or a repository-level script. This reflects the production-oriented rosbag replay focus, keeps demo cleanup straightforward, and lets the replayer reuse the generic ROS telemetry helper packages without presenting itself as sample code.
