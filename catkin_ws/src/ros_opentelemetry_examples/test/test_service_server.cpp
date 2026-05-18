#include <gtest/gtest.h>

#include <regex>
#include <string>

#include <ros_opentelemetry_cpp/ros_opentelemetry_cpp.hpp>
#include <ros_opentelemetry_examples/action_server.hpp>
#include <ros_opentelemetry_examples/bag_topic_subscriber.hpp>
#include <ros_opentelemetry_examples/service_server.hpp>
#include <ros_opentelemetry_examples/topic_subscriber.hpp>
#include <ros_opentelemetry_interfaces/KeyValue.h>

namespace {

auto metadataWithTraceparent(const std::string &traceparent)
    -> ros_opentelemetry_interfaces::TraceMetadata {
  ros_opentelemetry_interfaces::TraceMetadata metadata;
  ros_opentelemetry_interfaces::KeyValue item;
  item.key = "traceparent";
  item.value = traceparent;
  metadata.context.push_back(item);
  return metadata;
}

} // namespace

TEST(RosOpenTelemetryCpp, ExtractsTraceContextAndFormatsLogPrefix) {
  const auto metadata = metadataWithTraceparent(
      "00-1234567890abcdef1234567890abcdef-fedcba0987654321-01");

  ros_opentelemetry_cpp::extract_trace_context(metadata);

  const auto &state = ros_opentelemetry_cpp::current_trace_state();
  EXPECT_EQ("1234567890abcdef1234567890abcdef", state.trace_id);
  EXPECT_EQ("fedcba0987654321", state.parent_span_id);
  EXPECT_TRUE(std::regex_match(state.span_id, std::regex("[0-9a-f]{16}")));

  EXPECT_TRUE(std::regex_match(
      ros_opentelemetry_cpp::trace_prefix(),
      std::regex("\\[trace_id=1234567890abcdef1234567890abcdef "
                 "span_id=[0-9a-f]{16}\\] ")));
}

TEST(RosOpenTelemetryCpp, InjectsCurrentTraceContext) {
  const auto metadata = metadataWithTraceparent(
      "00-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-bbbbbbbbbbbbbbbb-01");
  ros_opentelemetry_cpp::extract_trace_context(metadata);

  const auto injected = ros_opentelemetry_cpp::inject_trace_context();

  ASSERT_EQ(1u, injected.context.size());
  EXPECT_EQ("traceparent", injected.context.front().key);
  EXPECT_TRUE(std::regex_match(
      injected.context.front().value,
      std::regex("00-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-[0-9a-f]{16}-01")));
}

TEST(TelemetryEchoServiceServer, HandlesHappyPathRequest) {
  ros_opentelemetry_cpp::setup_tracer("ros1_otel_service_server_test");
  ros_opentelemetry_examples::TelemetryEcho::Request request;
  ros_opentelemetry_examples::TelemetryEcho::Response response;
  request.run_id = "unit-happy-path";

  ASSERT_TRUE(handleTelemetryEcho(request, response));

  EXPECT_TRUE(response.success);
  EXPECT_EQ("unit-happy-path", response.run_id);
  EXPECT_EQ("echo", response.message);
  EXPECT_TRUE(response.trace_metadata.context.empty());
}

TEST(RosOpenTelemetryCpp, FormatsNodeHeartbeatMetricPayload) {
  ros_opentelemetry_cpp::setup_tracer("ros1_otel_service_server_test");

  const auto payload =
      ros_opentelemetry_cpp::node_heartbeat_metric_payload(
          "ros1_otel_service_server", 1234567890ULL, 42.25);

  EXPECT_NE(std::string::npos,
            payload.find("\"name\":\"ros_node_heartbeat_unixtime\""));
  EXPECT_NE(std::string::npos,
            payload.find("\"key\":\"node\",\"value\":{\"stringValue\":"
                         "\"ros1_otel_service_server\"}"));
  EXPECT_NE(std::string::npos,
            payload.find("\"asDouble\":42.250000"));
  EXPECT_NE(std::string::npos,
            payload.find("\"service.namespace\",\"value\":{\"stringValue\":"
                         "\"ros1-otel\"}"));
}

TEST(RosOpenTelemetryCpp, FormatsTopicMetricPayloads) {
  ros_opentelemetry_cpp::setup_tracer("ros1_otel_topic_subscriber_test");

  const auto messages_payload =
      ros_opentelemetry_cpp::topic_messages_metric_payload(
          "/telemetry_topic", "ok", 1234567890ULL, 1);
  EXPECT_NE(std::string::npos,
            messages_payload.find("\"name\":\"ros_topic_messages\""));
  EXPECT_NE(std::string::npos,
            messages_payload.find("\"key\":\"topic\",\"value\":{\"stringValue\":"
                                  "\"/telemetry_topic\"}"));
  EXPECT_NE(std::string::npos,
            messages_payload.find("\"key\":\"status\",\"value\":{\"stringValue\":"
                                  "\"ok\"}"));
  EXPECT_NE(std::string::npos, messages_payload.find("\"asInt\":\"1\""));

  const auto latency_payload =
      ros_opentelemetry_cpp::topic_latency_metric_payload(
          "/telemetry_topic", 1234567890ULL, 0.25);
  EXPECT_NE(std::string::npos,
            latency_payload.find("\"name\":\"ros_topic_latency_seconds\""));
  EXPECT_NE(std::string::npos,
            latency_payload.find("\"asDouble\":0.250000"));
}

TEST(TelemetryTopicSubscriber, HandlesMessageAndKeepsTraceContext) {
  ros_opentelemetry_examples::TelemetryTopic::Ptr message(
      new ros_opentelemetry_examples::TelemetryTopic());
  message->run_id = "topic-unit";
  message->sent_at.sec = 0;
  message->sent_at.nsec = 0;
  message->trace_metadata = metadataWithTraceparent(
      "00-eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee-ffffffffffffffff-01");

  handleTelemetryTopic(message);

  const auto &state = ros_opentelemetry_cpp::current_trace_state();
  EXPECT_EQ("eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee", state.trace_id);
  EXPECT_EQ("ffffffffffffffff", state.parent_span_id);
  EXPECT_TRUE(std::regex_match(state.span_id, std::regex("[0-9a-f]{16}")));
}

TEST(RosOpenTelemetryCpp, FormatsActionMetricPayloads) {
  ros_opentelemetry_cpp::setup_tracer("ros1_otel_action_server_test");

  const auto goals_payload =
      ros_opentelemetry_cpp::action_goals_metric_payload(
          "/telemetry_action", "accepted", 1234567890ULL, 1);
  EXPECT_NE(std::string::npos,
            goals_payload.find("\"name\":\"ros_action_goals\""));
  EXPECT_NE(std::string::npos,
            goals_payload.find("\"key\":\"action\",\"value\":{\"stringValue\":"
                               "\"/telemetry_action\"}"));
  EXPECT_NE(std::string::npos,
            goals_payload.find("\"key\":\"status\",\"value\":{\"stringValue\":"
                               "\"accepted\"}"));
  EXPECT_NE(std::string::npos, goals_payload.find("\"asInt\":\"1\""));

  const auto latency_payload =
      ros_opentelemetry_cpp::action_latency_metric_payload(
          "/telemetry_action", 1234567890ULL, 0.5);
  EXPECT_NE(std::string::npos,
            latency_payload.find("\"name\":\"ros_action_latency_seconds\""));
  EXPECT_NE(std::string::npos, latency_payload.find("\"asDouble\":0.500000"));

  const auto status_payload =
      ros_opentelemetry_cpp::action_status_metric_payload(
          "/telemetry_action", "succeeded", 1234567890ULL, 1);
  EXPECT_NE(std::string::npos,
            status_payload.find("\"name\":\"ros_action_status\""));
  EXPECT_NE(std::string::npos,
            status_payload.find("\"key\":\"status\",\"value\":{\"stringValue\":"
                                "\"succeeded\"}"));
}

TEST(TelemetryActionServer, HandlesGoalAndKeepsTraceContext) {
  ros_opentelemetry_examples::TelemetryActionGoal::Ptr goal(
      new ros_opentelemetry_examples::TelemetryActionGoal());
  ros_opentelemetry_examples::TelemetryActionResult result;
  goal->run_id = "action-unit";
  goal->sent_at.sec = 0;
  goal->sent_at.nsec = 0;
  goal->trace_metadata = metadataWithTraceparent(
      "00-99999999999999999999999999999999-8888888888888888-01");

  handleTelemetryActionGoal(goal, result);

  EXPECT_TRUE(result.success);
  EXPECT_EQ("action-unit", result.run_id);
  EXPECT_EQ("done", result.message);
  const auto &state = ros_opentelemetry_cpp::current_trace_state();
  EXPECT_EQ("99999999999999999999999999999999", state.trace_id);
  EXPECT_EQ("8888888888888888", state.parent_span_id);
  EXPECT_TRUE(std::regex_match(state.span_id, std::regex("[0-9a-f]{16}")));
}

TEST(RosOpenTelemetryCpp, FormatsBagTopicMetricPayloads) {
  ros_opentelemetry_cpp::setup_tracer("ros1_otel_bag_topic_subscriber_test");

  const auto messages_payload =
      ros_opentelemetry_cpp::bag_topic_messages_metric_payload(
          "/status/base_status", "/telemetry_bag/status/base_status", "ok",
          1234567890ULL, 1);
  EXPECT_NE(std::string::npos,
            messages_payload.find("\"name\":\"ros_bag_topic_messages\""));
  EXPECT_NE(std::string::npos,
            messages_payload.find("\"key\":\"original_topic\",\"value\":"
                                  "{\"stringValue\":\"/status/base_status\"}"));
  EXPECT_NE(std::string::npos,
            messages_payload.find("\"key\":\"instrumented_topic\",\"value\":"
                                  "{\"stringValue\":\"/telemetry_bag/status/"
                                  "base_status\"}"));
  EXPECT_NE(std::string::npos, messages_payload.find("\"asInt\":\"1\""));

  const auto latency_payload =
      ros_opentelemetry_cpp::bag_topic_latency_metric_payload(
          "/status/base_status", "/telemetry_bag/status/base_status",
          1234567890ULL, 0.75);
  EXPECT_NE(std::string::npos,
            latency_payload.find("\"name\":\"ros_bag_topic_latency_seconds\""));
  EXPECT_NE(std::string::npos, latency_payload.find("\"asDouble\":0.750000"));
}

TEST(BagTopicSubscriber, HandlesMessageAndKeepsTraceContext) {
  ros_opentelemetry_examples::BagTopicTelemetry::Ptr message(
      new ros_opentelemetry_examples::BagTopicTelemetry());
  message->original_topic = "/status/base_status";
  message->instrumented_topic = "/telemetry_bag/status/base_status";
  message->bag_index = 3;
  message->bag_stamp.sec = 0;
  message->bag_stamp.nsec = 0;
  message->message_type = "exr_msgs/MobileBaseStatus";
  message->message_md5 = "84f29e066a2f4f954d4005288dd20500";
  message->payload_hash = "abc123";
  message->trace_metadata = metadataWithTraceparent(
      "00-77777777777777777777777777777777-6666666666666666-01");

  handleBagTopicTelemetry(message);

  const auto &state = ros_opentelemetry_cpp::current_trace_state();
  EXPECT_EQ("77777777777777777777777777777777", state.trace_id);
  EXPECT_EQ("6666666666666666", state.parent_span_id);
  EXPECT_TRUE(std::regex_match(state.span_id, std::regex("[0-9a-f]{16}")));
}

auto main(int argc, char **argv) -> int {
  testing::InitGoogleTest(&argc, argv);
  return RUN_ALL_TESTS();
}
