#pragma once

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <map>
#include <random>
#include <sstream>
#include <string>

#include <ros/console.h>
#include <ros_opentelemetry_interfaces/KeyValue.h>
#include <ros_opentelemetry_interfaces/TraceMetadata.h>

namespace ros_opentelemetry_cpp {

struct TraceState {
  std::string trace_id;
  std::string parent_span_id;
  std::string span_id;
};

inline auto current_trace_state() -> TraceState & {
  static thread_local TraceState state;
  return state;
}

inline auto service_name() -> std::string & {
  static std::string name = "ros1_otel_cpp";
  return name;
}

inline void setup_tracer(const std::string &component_name,
                         const std::string &otlp_endpoint = "") {
  (void)otlp_endpoint;
  service_name() = component_name;
}

inline auto inject_trace_context()
    -> ros_opentelemetry_interfaces::TraceMetadata {
  ros_opentelemetry_interfaces::TraceMetadata metadata;
  const auto &state = current_trace_state();
  if (!state.trace_id.empty() && !state.span_id.empty()) {
    ros_opentelemetry_interfaces::KeyValue item;
    item.key = "traceparent";
    item.value = "00-" + state.trace_id + "-" + state.span_id + "-01";
    metadata.context.push_back(item);
  }
  return metadata;
}

inline auto random_hex(std::size_t width) -> std::string {
  static thread_local std::mt19937_64 generator{std::random_device{}()};
  std::ostringstream out;
  while (out.str().size() < width) {
    out << std::hex << std::setw(16) << std::setfill('0') << generator();
  }
  return out.str().substr(0, width);
}

inline auto json_escape(const std::string &value) -> std::string {
  std::ostringstream out;
  for (const char ch : value) {
    switch (ch) {
    case '\\':
      out << "\\\\";
      break;
    case '"':
      out << "\\\"";
      break;
    case '\n':
      out << "\\n";
      break;
    case '\r':
      out << "\\r";
      break;
    case '\t':
      out << "\\t";
      break;
    default:
      out << ch;
    }
  }
  return out.str();
}

inline auto now_unix_nanos() -> unsigned long long {
  const auto now = std::chrono::system_clock::now().time_since_epoch();
  return static_cast<unsigned long long>(
      std::chrono::duration_cast<std::chrono::nanoseconds>(now).count());
}

inline auto traces_endpoint() -> std::string {
  if (const char *endpoint = std::getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")) {
    return endpoint;
  }
  if (const char *base = std::getenv("OTEL_EXPORTER_OTLP_ENDPOINT")) {
    std::string value(base);
    while (!value.empty() && value.back() == '/') {
      value.pop_back();
    }
    return value + "/v1/traces";
  }
  return "http://otel-collector:4318/v1/traces";
}

inline auto metrics_endpoint() -> std::string {
  if (const char *endpoint = std::getenv("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT")) {
    return endpoint;
  }
  if (const char *base = std::getenv("OTEL_EXPORTER_OTLP_ENDPOINT")) {
    std::string value(base);
    while (!value.empty() && value.back() == '/') {
      value.pop_back();
    }
    return value + "/v1/metrics";
  }
  return "http://otel-collector:4318/v1/metrics";
}

inline void post_otlp_json(const std::string &payload,
                           const std::string &endpoint);

inline void extract_trace_context(
    const ros_opentelemetry_interfaces::TraceMetadata &trace_context) {
  auto &state = current_trace_state();
  state = TraceState{};
  for (const auto &item : trace_context.context) {
    if (item.key != "traceparent" || item.value.size() < 55) {
      continue;
    }
    state.trace_id = item.value.substr(3, 32);
    state.parent_span_id = item.value.substr(36, 16);
    state.span_id = random_hex(16);
    return;
  }
}

inline auto trace_prefix() -> std::string {
  const auto &state = current_trace_state();
  if (state.trace_id.empty() || state.span_id.empty()) {
    return std::string{};
  }
  return "[trace_id=" + state.trace_id + " span_id=" + state.span_id + "] ";
}

inline void info_traced(const std::string &message) {
  const std::string composed = trace_prefix() + message;
  ROS_INFO("%s", composed.c_str());
}

inline void emit_child_span_with_attribute(const std::string &name,
                                           const std::string &run_id,
                                           const std::string &attribute_key,
                                           const std::string &attribute_value,
                                           unsigned long long start_nanos,
                                           unsigned long long end_nanos) {
  const auto &state = current_trace_state();
  if (state.trace_id.empty() || state.parent_span_id.empty() ||
      state.span_id.empty()) {
    return;
  }

  const std::string payload =
      "{\"resourceSpans\":[{\"resource\":{\"attributes\":["
      "{\"key\":\"service.name\",\"value\":{\"stringValue\":\"" +
      json_escape(service_name()) +
      "\"}},{\"key\":\"service.namespace\",\"value\":{\"stringValue\":"
      "\"ros1-otel\"}}]},\"scopeSpans\":[{\"scope\":{\"name\":"
      "\"ros_opentelemetry_cpp\"},\"spans\":[{\"traceId\":\"" +
      state.trace_id + "\",\"spanId\":\"" + state.span_id +
      "\",\"parentSpanId\":\"" + state.parent_span_id + "\",\"name\":\"" +
      json_escape(name) +
      "\",\"kind\":2,\"startTimeUnixNano\":\"" + std::to_string(start_nanos) +
      "\",\"endTimeUnixNano\":\"" + std::to_string(end_nanos) +
      "\",\"attributes\":[{\"key\":\"run_id\",\"value\":{\"stringValue\":\"" +
      json_escape(run_id) +
      "\"}},{\"key\":\"" + json_escape(attribute_key) +
      "\",\"value\":{\"stringValue\":\"" + json_escape(attribute_value) +
      "\"}}]}]}]}]}";

  const std::string path =
      "/tmp/ros1_otel_span_" + state.span_id + "_" + random_hex(8) + ".json";
  {
    std::ofstream file(path);
    file << payload;
  }
  const std::string command = "curl -fsS -X POST -H 'Content-Type: "
                              "application/json' --data-binary @" +
                              path + " '" + traces_endpoint() + "' >/dev/null";
  (void)std::system(command.c_str());
  std::remove(path.c_str());
}

inline void emit_child_span(const std::string &name, const std::string &run_id,
                            unsigned long long start_nanos,
                            unsigned long long end_nanos) {
  emit_child_span_with_attribute(name, run_id, "ros.service",
                                 "/telemetry_echo", start_nanos, end_nanos);
}

inline void emit_child_span_for_topic(const std::string &name,
                                      const std::string &run_id,
                                      const std::string &topic,
                                      unsigned long long start_nanos,
                                      unsigned long long end_nanos) {
  emit_child_span_with_attribute(name, run_id, "ros.topic", topic, start_nanos,
                                 end_nanos);
}

inline void emit_child_span_for_action(const std::string &name,
                                       const std::string &run_id,
                                       const std::string &action,
                                       unsigned long long start_nanos,
                                       unsigned long long end_nanos) {
  emit_child_span_with_attribute(name, run_id, "ros.action", action,
                                 start_nanos, end_nanos);
}

inline void emit_child_span_for_bag_topic(
    const std::string &name, const std::string &original_topic,
    const std::string &instrumented_topic, unsigned int bag_index,
    const std::string &payload_hash, unsigned long long start_nanos,
    unsigned long long end_nanos) {
  const auto &state = current_trace_state();
  if (state.trace_id.empty() || state.parent_span_id.empty() ||
      state.span_id.empty()) {
    return;
  }

  const std::string payload =
      "{\"resourceSpans\":[{\"resource\":{\"attributes\":["
      "{\"key\":\"service.name\",\"value\":{\"stringValue\":\"" +
      json_escape(service_name()) +
      "\"}},{\"key\":\"service.namespace\",\"value\":{\"stringValue\":"
      "\"ros1-otel\"}}]},\"scopeSpans\":[{\"scope\":{\"name\":"
      "\"ros_opentelemetry_cpp\"},\"spans\":[{\"traceId\":\"" +
      state.trace_id + "\",\"spanId\":\"" + state.span_id +
      "\",\"parentSpanId\":\"" + state.parent_span_id + "\",\"name\":\"" +
      json_escape(name) +
      "\",\"kind\":2,\"startTimeUnixNano\":\"" + std::to_string(start_nanos) +
      "\",\"endTimeUnixNano\":\"" + std::to_string(end_nanos) +
      "\",\"attributes\":[{\"key\":\"original_topic\",\"value\":"
      "{\"stringValue\":\"" +
      json_escape(original_topic) +
      "\"}},{\"key\":\"instrumented_topic\",\"value\":{\"stringValue\":\"" +
      json_escape(instrumented_topic) +
      "\"}},{\"key\":\"bag_index\",\"value\":{\"intValue\":\"" +
      std::to_string(bag_index) +
      "\"}},{\"key\":\"payload_hash\",\"value\":{\"stringValue\":\"" +
      json_escape(payload_hash) + "\"}}]}]}]}]}";

  post_otlp_json(payload, traces_endpoint());
}

inline void post_otlp_json(const std::string &payload,
                           const std::string &endpoint) {
  const std::string path =
      "/tmp/ros1_otel_payload_" + random_hex(16) + ".json";
  {
    std::ofstream file(path);
    file << payload;
  }
  const std::string command = "curl -fsS -X POST -H 'Content-Type: "
                              "application/json' --data-binary @" +
                              path + " '" + endpoint + "' >/dev/null";
  (void)std::system(command.c_str());
  std::remove(path.c_str());
}

inline auto node_heartbeat_metric_payload(const std::string &node_name,
                                          unsigned long long time_nanos,
                                          double heartbeat_unix_time)
    -> std::string {
  std::ostringstream heartbeat_value;
  heartbeat_value << std::fixed << std::setprecision(6) << heartbeat_unix_time;
  return "{\"resourceMetrics\":[{\"resource\":{\"attributes\":["
         "{\"key\":\"service.name\",\"value\":{\"stringValue\":\"" +
         json_escape(service_name()) +
         "\"}},{\"key\":\"service.namespace\",\"value\":{\"stringValue\":"
         "\"ros1-otel\"}}]},\"scopeMetrics\":[{\"scope\":{\"name\":"
         "\"ros_opentelemetry_cpp\"},\"metrics\":[{\"name\":"
         "\"ros_node_heartbeat_unixtime\",\"gauge\":{\"dataPoints\":[{"
         "\"attributes\":[{\"key\":\"node\",\"value\":{\"stringValue\":\"" +
         json_escape(node_name) +
         "\"}}],\"timeUnixNano\":\"" + std::to_string(time_nanos) +
         "\",\"asDouble\":" + heartbeat_value.str() + "}]}}]}]}]}";
}

inline void record_node_heartbeat(const std::string &node_name) {
  const auto now_nanos = now_unix_nanos();
  const double now_seconds = static_cast<double>(now_nanos) / 1000000000.0;
  const std::string payload =
      node_heartbeat_metric_payload(node_name, now_nanos, now_seconds);
  post_otlp_json(payload, metrics_endpoint());
}

inline auto topic_messages_metric_payload(const std::string &topic,
                                          const std::string &status,
                                          unsigned long long time_nanos,
                                          unsigned long long count)
    -> std::string {
  return "{\"resourceMetrics\":[{\"resource\":{\"attributes\":["
         "{\"key\":\"service.name\",\"value\":{\"stringValue\":\"" +
         json_escape(service_name()) +
         "\"}},{\"key\":\"service.namespace\",\"value\":{\"stringValue\":"
         "\"ros1-otel\"}}]},\"scopeMetrics\":[{\"scope\":{\"name\":"
         "\"ros_opentelemetry_cpp\"},\"metrics\":[{\"name\":"
         "\"ros_topic_messages\",\"sum\":{\"aggregationTemporality\":2,"
         "\"isMonotonic\":true,\"dataPoints\":[{\"attributes\":[{\"key\":"
         "\"topic\",\"value\":{\"stringValue\":\"" +
         json_escape(topic) +
         "\"}},{\"key\":\"status\",\"value\":{\"stringValue\":\"" +
         json_escape(status) +
         "\"}}],\"timeUnixNano\":\"" + std::to_string(time_nanos) +
         "\",\"asInt\":\"" + std::to_string(count) + "\"}]}}]}]}]}";
}

inline auto topic_latency_metric_payload(const std::string &topic,
                                         unsigned long long time_nanos,
                                         double latency_seconds)
    -> std::string {
  std::ostringstream latency_value;
  latency_value << std::fixed << std::setprecision(6) << latency_seconds;
  return "{\"resourceMetrics\":[{\"resource\":{\"attributes\":["
         "{\"key\":\"service.name\",\"value\":{\"stringValue\":\"" +
         json_escape(service_name()) +
         "\"}},{\"key\":\"service.namespace\",\"value\":{\"stringValue\":"
         "\"ros1-otel\"}}]},\"scopeMetrics\":[{\"scope\":{\"name\":"
         "\"ros_opentelemetry_cpp\"},\"metrics\":[{\"name\":"
         "\"ros_topic_latency_seconds\",\"gauge\":{\"dataPoints\":[{"
         "\"attributes\":[{\"key\":\"topic\",\"value\":{\"stringValue\":\"" +
         json_escape(topic) +
         "\"}}],\"timeUnixNano\":\"" + std::to_string(time_nanos) +
         "\",\"asDouble\":" + latency_value.str() + "}]}}]}]}]}";
}

inline void record_topic_message(const std::string &topic,
                                 const std::string &status) {
  post_otlp_json(topic_messages_metric_payload(topic, status, now_unix_nanos(),
                                               1),
                 metrics_endpoint());
}

inline void record_topic_latency(const std::string &topic,
                                 double latency_seconds) {
  post_otlp_json(topic_latency_metric_payload(topic, now_unix_nanos(),
                                              latency_seconds),
                 metrics_endpoint());
}

inline auto action_goals_metric_payload(const std::string &action,
                                        const std::string &status,
                                        unsigned long long time_nanos,
                                        unsigned long long count)
    -> std::string {
  return "{\"resourceMetrics\":[{\"resource\":{\"attributes\":["
         "{\"key\":\"service.name\",\"value\":{\"stringValue\":\"" +
         json_escape(service_name()) +
         "\"}},{\"key\":\"service.namespace\",\"value\":{\"stringValue\":"
         "\"ros1-otel\"}}]},\"scopeMetrics\":[{\"scope\":{\"name\":"
         "\"ros_opentelemetry_cpp\"},\"metrics\":[{\"name\":"
         "\"ros_action_goals\",\"sum\":{\"aggregationTemporality\":2,"
         "\"isMonotonic\":true,\"dataPoints\":[{\"attributes\":[{\"key\":"
         "\"action\",\"value\":{\"stringValue\":\"" +
         json_escape(action) +
         "\"}},{\"key\":\"status\",\"value\":{\"stringValue\":\"" +
         json_escape(status) +
         "\"}}],\"timeUnixNano\":\"" + std::to_string(time_nanos) +
         "\",\"asInt\":\"" + std::to_string(count) + "\"}]}}]}]}]}";
}

inline auto action_latency_metric_payload(const std::string &action,
                                          unsigned long long time_nanos,
                                          double latency_seconds)
    -> std::string {
  std::ostringstream latency_value;
  latency_value << std::fixed << std::setprecision(6) << latency_seconds;
  return "{\"resourceMetrics\":[{\"resource\":{\"attributes\":["
         "{\"key\":\"service.name\",\"value\":{\"stringValue\":\"" +
         json_escape(service_name()) +
         "\"}},{\"key\":\"service.namespace\",\"value\":{\"stringValue\":"
         "\"ros1-otel\"}}]},\"scopeMetrics\":[{\"scope\":{\"name\":"
         "\"ros_opentelemetry_cpp\"},\"metrics\":[{\"name\":"
         "\"ros_action_latency_seconds\",\"gauge\":{\"dataPoints\":[{"
         "\"attributes\":[{\"key\":\"action\",\"value\":{\"stringValue\":\"" +
         json_escape(action) +
         "\"}}],\"timeUnixNano\":\"" + std::to_string(time_nanos) +
         "\",\"asDouble\":" + latency_value.str() + "}]}}]}]}]}";
}

inline auto action_status_metric_payload(const std::string &action,
                                         const std::string &status,
                                         unsigned long long time_nanos,
                                         int value) -> std::string {
  return "{\"resourceMetrics\":[{\"resource\":{\"attributes\":["
         "{\"key\":\"service.name\",\"value\":{\"stringValue\":\"" +
         json_escape(service_name()) +
         "\"}},{\"key\":\"service.namespace\",\"value\":{\"stringValue\":"
         "\"ros1-otel\"}}]},\"scopeMetrics\":[{\"scope\":{\"name\":"
         "\"ros_opentelemetry_cpp\"},\"metrics\":[{\"name\":"
         "\"ros_action_status\",\"gauge\":{\"dataPoints\":[{\"attributes\":"
         "[{\"key\":\"action\",\"value\":{\"stringValue\":\"" +
         json_escape(action) +
         "\"}},{\"key\":\"status\",\"value\":{\"stringValue\":\"" +
         json_escape(status) +
         "\"}}],\"timeUnixNano\":\"" + std::to_string(time_nanos) +
         "\",\"asInt\":\"" + std::to_string(value) + "\"}]}}]}]}]}";
}

inline void record_action_goal(const std::string &action,
                               const std::string &status) {
  post_otlp_json(action_goals_metric_payload(action, status, now_unix_nanos(),
                                             1),
                 metrics_endpoint());
}

inline void record_action_latency(const std::string &action,
                                  double latency_seconds) {
  post_otlp_json(action_latency_metric_payload(action, now_unix_nanos(),
                                               latency_seconds),
                 metrics_endpoint());
}

inline void record_action_status(const std::string &action,
                                 const std::string &status, int value) {
  post_otlp_json(action_status_metric_payload(action, status, now_unix_nanos(),
                                              value),
                 metrics_endpoint());
}

inline auto bag_topic_messages_metric_payload(
    const std::string &original_topic, const std::string &instrumented_topic,
    const std::string &status, unsigned long long time_nanos,
    unsigned long long count) -> std::string {
  return "{\"resourceMetrics\":[{\"resource\":{\"attributes\":["
         "{\"key\":\"service.name\",\"value\":{\"stringValue\":\"" +
         json_escape(service_name()) +
         "\"}},{\"key\":\"service.namespace\",\"value\":{\"stringValue\":"
         "\"ros1-otel\"}}]},\"scopeMetrics\":[{\"scope\":{\"name\":"
         "\"ros_opentelemetry_cpp\"},\"metrics\":[{\"name\":"
         "\"ros_bag_topic_messages\",\"sum\":{\"aggregationTemporality\":2,"
         "\"isMonotonic\":true,\"dataPoints\":[{\"attributes\":[{\"key\":"
         "\"original_topic\",\"value\":{\"stringValue\":\"" +
         json_escape(original_topic) +
         "\"}},{\"key\":\"instrumented_topic\",\"value\":{\"stringValue\":\"" +
         json_escape(instrumented_topic) +
         "\"}},{\"key\":\"status\",\"value\":{\"stringValue\":\"" +
         json_escape(status) +
         "\"}}],\"timeUnixNano\":\"" + std::to_string(time_nanos) +
         "\",\"asInt\":\"" + std::to_string(count) + "\"}]}}]}]}]}";
}

inline auto bag_topic_latency_metric_payload(
    const std::string &original_topic, const std::string &instrumented_topic,
    unsigned long long time_nanos, double latency_seconds) -> std::string {
  std::ostringstream latency_value;
  latency_value << std::fixed << std::setprecision(6) << latency_seconds;
  return "{\"resourceMetrics\":[{\"resource\":{\"attributes\":["
         "{\"key\":\"service.name\",\"value\":{\"stringValue\":\"" +
         json_escape(service_name()) +
         "\"}},{\"key\":\"service.namespace\",\"value\":{\"stringValue\":"
         "\"ros1-otel\"}}]},\"scopeMetrics\":[{\"scope\":{\"name\":"
         "\"ros_opentelemetry_cpp\"},\"metrics\":[{\"name\":"
         "\"ros_bag_topic_latency_seconds\",\"gauge\":{\"dataPoints\":[{"
         "\"attributes\":[{\"key\":\"original_topic\",\"value\":"
         "{\"stringValue\":\"" +
         json_escape(original_topic) +
         "\"}},{\"key\":\"instrumented_topic\",\"value\":{\"stringValue\":\"" +
         json_escape(instrumented_topic) +
         "\"}}],\"timeUnixNano\":\"" + std::to_string(time_nanos) +
         "\",\"asDouble\":" + latency_value.str() + "}]}}]}]}]}";
}

inline void record_bag_topic_message(const std::string &original_topic,
                                     const std::string &instrumented_topic,
                                     const std::string &status) {
  static std::map<std::string, unsigned long long> counts;
  const auto key = original_topic + "\x1f" + instrumented_topic + "\x1f" + status;
  const auto count = ++counts[key];
  post_otlp_json(bag_topic_messages_metric_payload(
                     original_topic, instrumented_topic, status,
                     now_unix_nanos(), count),
                 metrics_endpoint());
}

inline void record_bag_topic_latency(const std::string &original_topic,
                                     const std::string &instrumented_topic,
                                     double latency_seconds) {
  post_otlp_json(bag_topic_latency_metric_payload(
                     original_topic, instrumented_topic, now_unix_nanos(),
                     latency_seconds),
                 metrics_endpoint());
}

} // namespace ros_opentelemetry_cpp

#define ROS_INFO_TRACED(message)                                              \
  ::ros_opentelemetry_cpp::info_traced(message)
