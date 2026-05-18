# Correlate ROS 1 logs by tailing native ROS logs

The first ROS 1 telemetry implementation will keep native `rospy` and `roscpp` logging, prefix active `trace_id` and `span_id` values into log messages, and ingest ROS log output into Loki through log tailing. This follows the proven shape of the existing ROS 2 setup while avoiding early coupling to direct OpenTelemetry log SDK support in both Python and C++.
