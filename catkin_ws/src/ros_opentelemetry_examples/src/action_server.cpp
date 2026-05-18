#include <boost/bind.hpp>

#include <actionlib/server/simple_action_server.h>
#include <ros/ros.h>
#include <ros_opentelemetry_examples/action_server.hpp>

using TelemetryActionServer =
    actionlib::SimpleActionServer<ros_opentelemetry_examples::TelemetryActionAction>;

void executeTelemetryAction(
    const ros_opentelemetry_examples::TelemetryActionGoalConstPtr &goal,
    TelemetryActionServer *server) {
  ros_opentelemetry_examples::TelemetryActionResult result;
  handleTelemetryActionGoal(goal, result);
  server->setSucceeded(result);
}

auto main(int argc, char **argv) -> int {
  ros::init(argc, argv, "ros1_otel_action_server");
  ros_opentelemetry_cpp::setup_tracer("ros1_otel_action_server");
  ros_opentelemetry_cpp::record_node_heartbeat("ros1_otel_action_server");
  ros::NodeHandle node;
  TelemetryActionServer server(
      node, "/telemetry_action",
      boost::bind(&executeTelemetryAction, _1, &server), false);
  server.start();
  ROS_INFO("Telemetry action server ready");
  ros::spin();
  return 0;
}
