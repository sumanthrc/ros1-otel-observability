#include <ros/ros.h>
#include <ros_opentelemetry_examples/service_server.hpp>

auto main(int argc, char **argv) -> int {
  ros::init(argc, argv, "ros1_otel_service_server");
  ros_opentelemetry_cpp::setup_tracer("ros1_otel_service_server");
  ros_opentelemetry_cpp::record_node_heartbeat("ros1_otel_service_server");
  ros::NodeHandle node;
  auto service = node.advertiseService("/telemetry_echo", handleTelemetryEcho);
  ROS_INFO("Telemetry echo service ready");
  ros::spin();
  return 0;
}
