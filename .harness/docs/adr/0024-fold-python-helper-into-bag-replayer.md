# Fold Python helper into bag replayer

The rosbag telemetry refactor will fold the required Python OpenTelemetry helper behavior into `ros_opentelemetry_bag_replayer` and remove `ros_opentelemetry_py` if it has no other retained consumers. After removing the demo flows, C++ helper, and trace metadata interfaces, a separate generic Python helper package no longer carries its weight in the active testing-phase workspace.
