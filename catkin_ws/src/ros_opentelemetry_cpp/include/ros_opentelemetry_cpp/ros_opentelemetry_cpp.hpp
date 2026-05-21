#pragma once
#include <cstdlib>
#include <array>
#include <map>
#include <memory>
#include <string>
#include <utility>
#include <unistd.h>

#include <opentelemetry/context/context.h>
#include <opentelemetry/context/propagation/global_propagator.h>
#include <opentelemetry/context/propagation/text_map_propagator.h>
#include <opentelemetry/context/runtime_context.h>
#include <opentelemetry/exporters/otlp/otlp_grpc_metric_exporter_factory.h>
#include <opentelemetry/exporters/otlp/otlp_grpc_metric_exporter_options.h>
#include <opentelemetry/exporters/otlp/otlp_grpc_exporter_factory.h>
#include <opentelemetry/exporters/otlp/otlp_grpc_exporter_options.h>
#include <opentelemetry/metrics/provider.h>
#include <opentelemetry/nostd/span.h>
#include <opentelemetry/sdk/metrics/export/periodic_exporting_metric_reader_factory.h>
#include <opentelemetry/sdk/metrics/export/periodic_exporting_metric_reader_options.h>
#include <opentelemetry/sdk/metrics/meter_provider_factory.h>
#include <opentelemetry/sdk/metrics/view/view_registry_factory.h>
#include <opentelemetry/sdk/resource/resource.h>
#include <opentelemetry/sdk/resource/semantic_conventions.h>
#include <opentelemetry/sdk/trace/batch_span_processor.h>
#include <opentelemetry/sdk/trace/exporter.h>
#include <opentelemetry/sdk/trace/tracer_provider_factory.h>
#include <opentelemetry/trace/context.h>
#include <opentelemetry/trace/propagation/http_trace_context.h>  // W3C TraceContext propagator
#include <opentelemetry/trace/provider.h>
#include <opentelemetry/trace/semantic_conventions.h>
#include <opentelemetry/trace/span.h>
#include <opentelemetry/trace/trace_id.h>
#include <opentelemetry/trace/tracer.h>

#include <ros/ros.h>
#include <ros_opentelemetry_interfaces/KeyValue.h>
#include <ros_opentelemetry_interfaces/TraceMetadata.h>

namespace ros_opentelemetry_cpp {

namespace otel = opentelemetry;
namespace sdk = opentelemetry::sdk;
namespace trace = opentelemetry::trace;
namespace ctx = opentelemetry::context;
namespace ctxprop = opentelemetry::context::propagation;
namespace traceprop = opentelemetry::trace::propagation;

using GlobalPropagator = ctxprop::GlobalTextMapPropagator;

namespace attributes {
inline constexpr const char *kRosTopicName = "ros.topic.name";
inline constexpr const char *kRosNodeName = "ros.node.name";
inline constexpr const char *kRobotChargerCharging = "robot.charger.charging";
inline constexpr const char *kRobotChargerFault = "robot.charger.fault";
inline constexpr const char *kRobotDockDocked = "robot.dock.docked";
inline constexpr const char *kRobotSafetyEstop =
    "robot.safety.emergency_switch_pressed";
inline constexpr const char *kRobotMotorRelayEnabled =
    "robot.motor.relay_enabled";
inline constexpr const char *kRobotMotionState = "robot.motion.state";
inline constexpr const char *kPipelineLatency = "pipeline.latency";
} // namespace attributes

class MapCarrier : public ctxprop::TextMapCarrier {
public:
  explicit MapCarrier(std::map<std::string, std::string> &map_carrier)
      : map_(map_carrier) {}

  [[nodiscard]] auto Get(otel::nostd::string_view key) const noexcept
      -> otel::nostd::string_view override {
    auto iter = map_.find(std::string(key));
    if (iter == map_.end()) {
      return {};
    }
    return iter->second;
  }

  void Set(otel::nostd::string_view key,
           otel::nostd::string_view value) noexcept override {
    map_[std::string(key)] = std::string(value);
  }

private:
  std::map<std::string, std::string> &map_;
};

inline auto make_resource(const std::string &service_name)
    -> sdk::resource::Resource {
  using namespace sdk::resource;
  std::string service_version = "0.1.0";
  if (const char *env = std::getenv("ROS_OTEL_SERVICE_VERSION")) {
    service_version = env;
  } else if (const char *env = std::getenv("OTEL_SERVICE_VERSION")) {
    service_version = env;
  }

  std::string service_instance_id;
  if (const char *env = std::getenv("ROS_OTEL_SERVICE_INSTANCE_ID")) {
    service_instance_id = env;
  } else if (const char *env = std::getenv("OTEL_SERVICE_INSTANCE_ID")) {
    service_instance_id = env;
  } else {
    std::array<char, 256> hostname = {};
    if (gethostname(hostname.data(), hostname.size() - 1) == 0) {
      service_instance_id = std::string(hostname.data()) + "/" + service_name;
    } else {
      service_instance_id = service_name;
    }
  }

  return Resource::Create({
      {SemanticConventions::kServiceName, service_name},
      {SemanticConventions::kServiceNamespace, "ros1-otel"},
      {SemanticConventions::kServiceVersion, service_version},
      {SemanticConventions::kServiceInstanceId, service_instance_id},
  });
}

inline void setup_tracer(const std::string &service_name,
                         const std::string &otlp_grpc_endpoint = "") {
  opentelemetry::exporter::otlp::OtlpGrpcExporterOptions opts;
  if (!otlp_grpc_endpoint.empty()) {
    opts.endpoint = otlp_grpc_endpoint;
  } else if (const char *env = std::getenv("OTLP_GRPC_ENDPOINT")) {
    opts.endpoint = env;
  } else {
    // Compose-default: collector container, gRPC port.
    opts.endpoint = "otel-collector:4317";
  }
  auto exporter =
      opentelemetry::exporter::otlp::OtlpGrpcExporterFactory::Create(opts);
  sdk::trace::BatchSpanProcessorOptions bs_opts;
  auto processor = std::unique_ptr<sdk::trace::SpanProcessor>(
      new sdk::trace::BatchSpanProcessor(std::move(exporter), bs_opts));
  auto provider_unique = sdk::trace::TracerProviderFactory::Create(
      std::move(processor), make_resource(service_name));
  std::shared_ptr<trace::TracerProvider> std_provider(
      std::move(provider_unique));
  otel::nostd::shared_ptr<trace::TracerProvider> provider(std_provider);
  trace::Provider::SetTracerProvider(provider);

  opentelemetry::exporter::otlp::OtlpGrpcMetricExporterOptions metric_opts;
  metric_opts.endpoint = opts.endpoint;
  auto metric_exporter =
      opentelemetry::exporter::otlp::OtlpGrpcMetricExporterFactory::Create(
          metric_opts);
  sdk::metrics::PeriodicExportingMetricReaderOptions reader_opts;
  reader_opts.export_interval_millis = std::chrono::milliseconds(1000);
  reader_opts.export_timeout_millis = std::chrono::milliseconds(500);
  auto metric_reader =
      sdk::metrics::PeriodicExportingMetricReaderFactory::Create(
          std::move(metric_exporter), reader_opts);
  auto meter_provider_unique = sdk::metrics::MeterProviderFactory::Create(
      sdk::metrics::ViewRegistryFactory::Create(), make_resource(service_name));
  meter_provider_unique->AddMetricReader(
      std::shared_ptr<sdk::metrics::MetricReader>(std::move(metric_reader)));
  std::shared_ptr<opentelemetry::metrics::MeterProvider> meter_provider(
      std::move(meter_provider_unique));
  opentelemetry::metrics::Provider::SetMeterProvider(
      opentelemetry::nostd::shared_ptr<opentelemetry::metrics::MeterProvider>(
          meter_provider));

  // Register W3C TraceContext as the global propagator so inject/extract
  // go through the SDK registry rather than a hardcoded implementation.
  GlobalPropagator::SetGlobalPropagator(
      otel::nostd::shared_ptr<ctxprop::TextMapPropagator>(
          new traceprop::HttpTraceContext()));
}

// Inject the current span context into a ROS TraceMetadata message.
inline auto inject_trace_context()
    -> ros_opentelemetry_interfaces::TraceMetadata {
  std::map<std::string, std::string> carrier;
  MapCarrier car(carrier);
  GlobalPropagator::GetGlobalPropagator()->Inject(
      car, ctx::RuntimeContext::GetCurrent());
  ros_opentelemetry_interfaces::TraceMetadata msg;
  msg.context.reserve(carrier.size());
  for (auto &kv : carrier) {
    ros_opentelemetry_interfaces::KeyValue pair;
    pair.key = kv.first;
    pair.value = kv.second;
    msg.context.push_back(std::move(pair));
  }
  return msg;
}

// Extract a span context from a received ROS TraceMetadata message.
inline auto extract_trace_context(
    const ros_opentelemetry_interfaces::TraceMetadata *trace_context)
    -> ctx::Context {
  if (trace_context == nullptr || trace_context->context.empty()) {
    return ctx::Context{};
  }
  std::map<std::string, std::string> carrier_map;
  for (const auto &kv : trace_context->context) {
    carrier_map.emplace(kv.key, kv.value);
  }
  MapCarrier car(carrier_map);
  auto context = ctx::Context{};
  return GlobalPropagator::GetGlobalPropagator()->Extract(car, context);
}

inline auto trace_prefix() -> std::string {
  auto current_span =
      trace::GetSpan(ctx::RuntimeContext::GetCurrent());
  if (!current_span) {
    return std::string{};
  }
  auto span_context = current_span->GetContext();
  if (!span_context.IsValid()) {
    return std::string{};
  }
  std::array<char, 32> trace_id = {0};
  std::array<char, 16> span_id = {0};
  span_context.trace_id().ToLowerBase16(trace_id);
  span_context.span_id().ToLowerBase16(span_id);
  return "[trace_id=" + std::string(trace_id.data(), 32) +
         " span_id=" + std::string(span_id.data(), 16) + "] ";
}

template <typename... Args>
inline void info_traced(const char *fmt, Args &&...args) {
  const std::string composed = trace_prefix() + fmt;
  if constexpr (sizeof...(Args) == 0) {
    ROS_INFO("%s", composed.c_str());
  } else {
    ROS_INFO(composed.c_str(), std::forward<Args>(args)...);
  }
}

template <typename... Args>
inline void warn_traced(const char *fmt, Args &&...args) {
  const std::string composed = trace_prefix() + fmt;
  if constexpr (sizeof...(Args) == 0) {
    ROS_WARN("%s", composed.c_str());
  } else {
    ROS_WARN(composed.c_str(), std::forward<Args>(args)...);
  }
}

template <typename... Args>
inline void error_traced(const char *fmt, Args &&...args) {
  const std::string composed = trace_prefix() + fmt;
  if constexpr (sizeof...(Args) == 0) {
    ROS_ERROR("%s", composed.c_str());
  } else {
    ROS_ERROR(composed.c_str(), std::forward<Args>(args)...);
  }
}

#define ROS_INFO_TRACED(fmt, ...)                                              \
  ::ros_opentelemetry_cpp::info_traced(fmt, ##__VA_ARGS__)
#define ROS_WARN_TRACED(fmt, ...)                                              \
  ::ros_opentelemetry_cpp::warn_traced(fmt, ##__VA_ARGS__)
#define ROS_ERROR_TRACED(fmt, ...)                                             \
  ::ros_opentelemetry_cpp::error_traced(fmt, ##__VA_ARGS__)

} // namespace ros_opentelemetry_cpp
