#pragma once

#include <ros_opentelemetry_cpp/ros_opentelemetry_cpp.hpp>
#include <ros_opentelemetry_examples/TelemetryEcho.h>

inline auto
handleTelemetryEcho(ros_opentelemetry_examples::TelemetryEcho::Request &req,
                    ros_opentelemetry_examples::TelemetryEcho::Response &res)
    -> bool {
  ros_opentelemetry_cpp::extract_trace_context(req.trace_metadata);
  const auto start = ros_opentelemetry_cpp::now_unix_nanos();
  ros_opentelemetry_cpp::record_node_heartbeat("ros1_otel_service_server");
  ROS_INFO_TRACED("Telemetry echo request received run_id=" + req.run_id);
  res.run_id = req.run_id;
  res.success = true;
  res.message = "echo";
  res.trace_metadata = ros_opentelemetry_cpp::inject_trace_context();
  const auto end = ros_opentelemetry_cpp::now_unix_nanos();
  ros_opentelemetry_cpp::emit_child_span("telemetry_echo server", req.run_id,
                                         start, end);
  return true;
}
