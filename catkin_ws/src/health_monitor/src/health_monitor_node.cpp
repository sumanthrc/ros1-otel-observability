#include <ros/ros.h>

#include <opentelemetry/context/runtime_context.h>
#include <opentelemetry/nostd/shared_ptr.h>
#include <opentelemetry/trace/provider.h>
#include <opentelemetry/trace/scope.h>
#include <opentelemetry/trace/span.h>
#include <opentelemetry/trace/tracer.h>

#include "ros_opentelemetry_cpp/ros_opentelemetry_cpp.hpp"
#include <ros1_otel_pipeline_msgs/MonitoredStatus.h>

namespace {

namespace trace = opentelemetry::trace;
namespace ctx = opentelemetry::context;

opentelemetry::nostd::shared_ptr<trace::Tracer> g_tracer;

void callback(const ros1_otel_pipeline_msgs::MonitoredStatus::ConstPtr &msg) {
  auto parent_ctx =
      ros_opentelemetry_cpp::extract_trace_context(&msg->trace_metadata);
  auto token = ctx::RuntimeContext::Attach(parent_ctx);

  // parent_ctx is already attached to the runtime; StartSpan picks it up.
  auto span = g_tracer->StartSpan("health_monitor::evaluate_health");
  auto scope = g_tracer->WithActiveSpan(span);

  const auto &p = msg->payload;
  span->SetAttribute(ros_opentelemetry_cpp::attributes::kRosNodeName,
                     "health_monitor");
  span->SetAttribute(ros_opentelemetry_cpp::attributes::kRosTopicName,
                     "/monitored/base_status");
  span->SetAttribute(ros_opentelemetry_cpp::attributes::kRobotSafetyEstop,
                     p.emergency_switch_pressed);
  span->SetAttribute(ros_opentelemetry_cpp::attributes::kRobotMotorRelayEnabled,
                     p.motor_relay_enabled);
  span->SetAttribute(ros_opentelemetry_cpp::attributes::kRobotChargerFault,
                     p.charger_fault);
  span->SetAttribute(ros_opentelemetry_cpp::attributes::kRobotDockDocked,
                     p.docked);
  span->SetAttribute(ros_opentelemetry_cpp::attributes::kRobotMotionState,
                     static_cast<int>(p.motion_state));

  if (p.emergency_switch_pressed) {
    span->SetStatus(trace::StatusCode::kError, "emergency_switch_pressed=true");
    ROS_ERROR_TRACED("ESTOP active — emergency switch pressed");
  } else {
    ROS_INFO_TRACED("health OK");
  }

  span->End();
}

} // namespace

int main(int argc, char **argv) {
  ros::init(argc, argv, "health_monitor");
  ros::NodeHandle nh;

  std::string otlp_endpoint;
  nh.param<std::string>("otlp_grpc_endpoint", otlp_endpoint, "");
  ros_opentelemetry_cpp::setup_tracer("health_monitor", otlp_endpoint);

  g_tracer = trace::Provider::GetTracerProvider()->GetTracer("health_monitor");

  auto sub = nh.subscribe(
      "/monitored/base_status", 10,
      static_cast<void (*)(
          const ros1_otel_pipeline_msgs::MonitoredStatus::ConstPtr &)>(
          &callback));

  ROS_INFO("[health_monitor] ready — subscribed to /monitored/base_status");
  ros::spin();
  return 0;
}
