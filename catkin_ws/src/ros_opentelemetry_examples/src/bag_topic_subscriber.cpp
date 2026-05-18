#include <ros/ros.h>
#include <ros_opentelemetry_examples/bag_topic_subscriber.hpp>

auto main(int argc, char **argv) -> int {
  ros::init(argc, argv, "ros1_otel_bag_topic_subscriber");
  ros_opentelemetry_cpp::setup_tracer("ros1_otel_bag_topic_subscriber");
  ros_opentelemetry_cpp::record_node_heartbeat("ros1_otel_bag_topic_subscriber");
  ros::NodeHandle node("~");
  std::string instrumented_topic = "/telemetry_bag/status/base_status";
  node.param<std::string>("instrumented_topic", instrumented_topic,
                          instrumented_topic);
  auto subscriber = node.subscribe(instrumented_topic, 10, handleBagTopicTelemetry);
  ROS_INFO("Bag topic subscriber ready topic=%s", instrumented_topic.c_str());
  ros::spin();
  return 0;
}
