#pragma once

#include <ros_opentelemetry_cpp/ros_opentelemetry_cpp.hpp>
#include <ros_opentelemetry_examples/BagTopicTelemetry.h>

inline void handleBagTopicTelemetry(
    const ros_opentelemetry_examples::BagTopicTelemetry::ConstPtr &msg) {
  ros_opentelemetry_cpp::extract_trace_context(msg->trace_metadata);
  const auto start = ros_opentelemetry_cpp::now_unix_nanos();
  const auto bag_nanos = static_cast<unsigned long long>(
      msg->bag_stamp.sec) * 1000000000ULL +
      static_cast<unsigned long long>(msg->bag_stamp.nsec);
  const double latency_seconds =
      bag_nanos > 0 && start >= bag_nanos
          ? static_cast<double>(start - bag_nanos) / 1000000000.0
          : 0.0;

  ros_opentelemetry_cpp::record_node_heartbeat("ros1_otel_bag_topic_subscriber");
  ros_opentelemetry_cpp::record_bag_topic_message(
      msg->original_topic, msg->instrumented_topic, "ok");
  ros_opentelemetry_cpp::record_bag_topic_latency(
      msg->original_topic, msg->instrumented_topic, latency_seconds);
  ROS_INFO_TRACED("Bag topic message received original_topic=" +
                  msg->original_topic + " instrumented_topic=" +
                  msg->instrumented_topic + " bag_index=" +
                  std::to_string(msg->bag_index) + " bag_stamp=" +
                  std::to_string(msg->bag_stamp.toSec()) + " payload_hash=" +
                  msg->payload_hash);
  const auto end = ros_opentelemetry_cpp::now_unix_nanos();
  ros_opentelemetry_cpp::emit_child_span_for_bag_topic(
      "bag_topic subscriber message", msg->original_topic,
      msg->instrumented_topic, msg->bag_index, msg->payload_hash, start, end);
}
