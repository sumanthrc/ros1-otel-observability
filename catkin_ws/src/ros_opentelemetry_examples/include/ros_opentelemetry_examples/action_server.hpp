#pragma once

#include <ros_opentelemetry_cpp/ros_opentelemetry_cpp.hpp>
#include <ros_opentelemetry_examples/TelemetryActionAction.h>

inline void handleTelemetryActionGoal(
    const ros_opentelemetry_examples::TelemetryActionGoalConstPtr &goal,
    ros_opentelemetry_examples::TelemetryActionResult &result) {
  ros_opentelemetry_cpp::extract_trace_context(goal->trace_metadata);
  const auto handling_start = ros_opentelemetry_cpp::now_unix_nanos();
  const auto sent_nanos = static_cast<unsigned long long>(
      goal->sent_at.sec) * 1000000000ULL +
      static_cast<unsigned long long>(goal->sent_at.nsec);
  const double latency_seconds =
      sent_nanos > 0 && handling_start >= sent_nanos
          ? static_cast<double>(handling_start - sent_nanos) / 1000000000.0
          : 0.0;

  ros_opentelemetry_cpp::record_node_heartbeat("ros1_otel_action_server");
  ros_opentelemetry_cpp::record_action_goal("/telemetry_action", "accepted");
  ROS_INFO_TRACED("Telemetry action goal received run_id=" + goal->run_id);
  const auto handling_end = ros_opentelemetry_cpp::now_unix_nanos();
  ros_opentelemetry_cpp::emit_child_span_for_action(
      "telemetry_action goal handling", goal->run_id, "/telemetry_action",
      handling_start, handling_end);

  ros_opentelemetry_cpp::current_trace_state().span_id =
      ros_opentelemetry_cpp::random_hex(16);
  const auto execution_start = ros_opentelemetry_cpp::now_unix_nanos();
  ROS_INFO_TRACED("Telemetry action executing run_id=" + goal->run_id);
  result.run_id = goal->run_id;
  result.success = true;
  result.message = "done";
  ros_opentelemetry_cpp::record_action_latency("/telemetry_action",
                                               latency_seconds);
  ros_opentelemetry_cpp::record_action_status("/telemetry_action", "succeeded",
                                              1);
  const auto execution_end = ros_opentelemetry_cpp::now_unix_nanos();
  ros_opentelemetry_cpp::emit_child_span_for_action(
      "telemetry_action execution", goal->run_id, "/telemetry_action",
      execution_start, execution_end);
}
