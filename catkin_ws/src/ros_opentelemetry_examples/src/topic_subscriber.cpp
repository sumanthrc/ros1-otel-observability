#include <ros/ros.h>
#include <ros_opentelemetry_examples/topic_subscriber.hpp>

auto main(int argc, char **argv) -> int {
  ros::init(argc, argv, "ros1_otel_topic_subscriber");
  ros_opentelemetry_cpp::setup_tracer("ros1_otel_topic_subscriber");
  ros_opentelemetry_cpp::record_node_heartbeat("ros1_otel_topic_subscriber");
  ros::NodeHandle node;
  auto subscriber =
      node.subscribe("/telemetry_topic", 10, handleTelemetryTopic);
  ROS_INFO("Telemetry topic subscriber ready");
  ros::spin();
  return 0;
}
