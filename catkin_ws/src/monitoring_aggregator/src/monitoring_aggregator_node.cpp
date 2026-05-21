#include <chrono>
#include <cstdint>

#include <ros/ros.h>
#include <ros/time.h>

#include <opentelemetry/context/runtime_context.h>
#include <opentelemetry/metrics/provider.h>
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
std::uint64_t g_msg_count = 0;

// Metrics instruments (raw pointers; lifetime is the process).
opentelemetry::nostd::unique_ptr<
    opentelemetry::metrics::Histogram<double>>
    g_latency_hist;
opentelemetry::nostd::unique_ptr<
    opentelemetry::metrics::Counter<uint64_t>>
    g_msg_counter;

void callback(const ros1_otel_pipeline_msgs::MonitoredStatus::ConstPtr &msg) {
  auto parent_ctx =
      ros_opentelemetry_cpp::extract_trace_context(&msg->trace_metadata);
  auto token = ctx::RuntimeContext::Attach(parent_ctx);

  // parent_ctx is already attached to the runtime; StartSpan picks it up.
  auto span =
      g_tracer->StartSpan("monitoring_aggregator::aggregate_status");
  auto scope = g_tracer->WithActiveSpan(span);

  ++g_msg_count;
  const double wall_now =
      std::chrono::duration<double>(
          std::chrono::system_clock::now().time_since_epoch())
          .count();
  const double pipeline_latency = wall_now - msg->received_at;
  const uint32_t seq = msg->payload.header.seq;

  span->SetAttribute(ros_opentelemetry_cpp::attributes::kRosNodeName,
                     "monitoring_aggregator");
  span->SetAttribute(ros_opentelemetry_cpp::attributes::kRosTopicName,
                     "/monitored/base_status");
  span->SetAttribute(ros_opentelemetry_cpp::attributes::kPipelineLatency,
                     pipeline_latency);

  if (g_latency_hist) {
    g_latency_hist->Record(pipeline_latency, {});
  }
  if (g_msg_counter) {
    g_msg_counter->Add(1, {});
  }

  ROS_INFO_TRACED("seq=%u latency=%.4fs total=%lu", seq, pipeline_latency,
                  g_msg_count);

  span->End();
}

} // namespace

int main(int argc, char **argv) {
  ros::init(argc, argv, "monitoring_aggregator");
  ros::NodeHandle nh;

  std::string otlp_endpoint;
  nh.param<std::string>("otlp_grpc_endpoint", otlp_endpoint, "");
  ros_opentelemetry_cpp::setup_tracer("monitoring_aggregator", otlp_endpoint);

  g_tracer =
      trace::Provider::GetTracerProvider()->GetTracer("monitoring_aggregator");

  // Set up metrics instruments.
  auto meter = opentelemetry::metrics::Provider::GetMeterProvider()->GetMeter(
      "monitoring_aggregator");
  g_latency_hist = meter->CreateDoubleHistogram(
      "pipeline.latency",
      "Live pipeline latency from gpio_node receipt to aggregation", "s");
  g_msg_counter = meter->CreateUInt64Counter(
      "pipeline.message", "Total messages aggregated");

  auto sub = nh.subscribe(
      "/monitored/base_status", 10,
      static_cast<void (*)(
          const ros1_otel_pipeline_msgs::MonitoredStatus::ConstPtr &)>(
          &callback));

  ROS_INFO("[monitoring_aggregator] ready — subscribed to /monitored/base_status");
  ros::spin();
  return 0;
}
