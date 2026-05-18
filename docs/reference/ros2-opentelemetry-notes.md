# ROS 2 OpenTelemetry Reference Notes

These notes summarize the stable design ideas from the existing ROS 2 OpenTelemetry implementation. Future agents in the isolated `ros1-otel` container should use this file as reference instead of mounting the parent `opentelemetry/` directory.

## What To Carry Forward

**Trace context carrier**

The ROS 2 implementation uses a dedicated interface package with:

```text
KeyValue.msg:
  string key
  string value

TraceMetadata.msg:
  KeyValue[] context
```

ROS messages, services, or actions that need cross-node trace propagation include an explicit `TraceMetadata trace_metadata` field.

**Public API shape**

Keep the ROS 1 public API aligned with the ROS 2 concepts:

```python
setup_tracer(component_name)
inject_trace_context()
extract_trace_context(trace_metadata)
wrap_logger(rospy_logger)
```

```cpp
ros_opentelemetry_cpp::setup_tracer(...)
ros_opentelemetry_cpp::inject_trace_context()
ros_opentelemetry_cpp::extract_trace_context(...)
ROS_INFO_TRACED(...)
```

The ROS 1 implementation should be native to `rospy`, `roscpp`, and `catkin`; API continuity does not mean copying ROS 2 internals.

**Propagation behavior**

The implementation serializes W3C trace context into the `TraceMetadata` carrier at the producing node and extracts it at the consuming node. The consumer attaches the extracted context before creating child spans, so traces show parent-child relationships across ROS communication boundaries.

**Log correlation**

When a valid active span exists, traced loggers prefix ROS log messages with:

```text
[trace_id=<32 lowercase hex chars> span_id=<16 lowercase hex chars>]
```

The collector can tail normal ROS logs and parse those IDs so Loki/Grafana can correlate logs with traces.

**Collector boundary**

ROS nodes export telemetry to the OpenTelemetry Collector. The collector owns backend routing:

- traces to Jaeger
- metrics to Prometheus-compatible scraping/export
- logs to Loki

Do not couple ROS 1 libraries directly to Grafana, Jaeger, Prometheus, or Loki APIs.

**First slice pattern**

The ROS 2 example proves cross-language propagation with a Python producer and C++ consumer. The ROS 1 Telemetry Slice keeps that shape but uses a smaller service flow:

1. Python service client starts a root span.
2. Python client injects `TraceMetadata` into the service request.
3. C++ service server extracts the trace context.
4. C++ server creates child spans and traced logs.
5. Metrics report request count, request latency, and node health.
6. Verification queries Jaeger, Loki, Prometheus, and Grafana APIs.

## What Not To Carry Forward

- Do not use ROS 2 build tooling: `ament`, `rosidl`, `colcon`, `rclpy`, `rclcpp`, or `ros2 launch`.
- Do not port the full KUKA/MoveIt example as the first slice.
- Do not copy the SigNoz deployment; the ROS 1 stack uses Jaeger, Prometheus, Loki, and Grafana.
- Do not mount the parent `opentelemetry/` directory into the agent dev container.
