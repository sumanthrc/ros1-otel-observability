#pragma once

#include <ros_opentelemetry_cpp/ros_opentelemetry_cpp.hpp>
#include <ros_opentelemetry_examples/TelemetryTopic.h>

inline void handleTelemetryTopic(
    const ros_opentelemetry_examples::TelemetryTopic::ConstPtr &msg) {
  ros_opentelemetry_cpp::extract_trace_context(msg->trace_metadata);
  const auto start = ros_opentelemetry_cpp::now_unix_nanos();
  const auto sent_nanos = static_cast<unsigned long long>(
      msg->sent_at.sec) * 1000000000ULL +
      static_cast<unsigned long long>(msg->sent_at.nsec);
  const double latency_seconds =
      sent_nanos > 0 && start >= sent_nanos
          ? static_cast<double>(start - sent_nanos) / 1000000000.0
          : 0.0;

  ros_opentelemetry_cpp::record_node_heartbeat("ros1_otel_topic_subscriber");
  ros_opentelemetry_cpp::record_topic_message("/telemetry_topic", "ok");
  ros_opentelemetry_cpp::record_topic_latency("/telemetry_topic",
                                              latency_seconds);
  ROS_INFO_TRACED("Telemetry topic message received run_id=" + msg->run_id);
  const auto end = ros_opentelemetry_cpp::now_unix_nanos();
  ros_opentelemetry_cpp::emit_child_span_for_topic(
      "telemetry_topic subscriber", msg->run_id, "/telemetry_topic", start,
      end);
}
