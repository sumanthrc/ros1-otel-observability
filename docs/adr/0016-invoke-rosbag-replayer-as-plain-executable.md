# Invoke rosbag replayer as plain executable

The rosbag telemetry replayer will expose an operator-facing plain executable rather than requiring `rosrun`. It may still live in a catkin package for workspace organization and dependency management, but replay verification and documentation should call the executable directly so the testing-phase pipeline stays independent of `roscore` and ROS node launch ergonomics.
