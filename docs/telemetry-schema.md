# Live Pipeline Telemetry Schema

This workspace uses project-owned OpenTelemetry names for ROS 1 live pipeline telemetry.

## Resource Attributes

Use these attributes to identify which ROS component emitted a span, metric, or log.

| Attribute | Type | Meaning | Source |
|---|---|---|---|
| `service.name` | string | ROS node or component name, such as `gpio_node` or `monitoring_aggregator` | Python/C++ OpenTelemetry helpers |
| `service.namespace` | string | Project namespace, currently `ros1-otel` | Python/C++ helpers and Collector resource processor |
| `service.version` | string | Software version. Defaults to `0.1.0`; override with `ROS_OTEL_SERVICE_VERSION` or `OTEL_SERVICE_VERSION` | Python/C++ helpers |
| `service.instance.id` | string | Stable process or robot instance identity. Defaults to `<hostname>/<service.name>`; override with `ROS_OTEL_SERVICE_INSTANCE_ID` or `OTEL_SERVICE_INSTANCE_ID` | Python/C++ helpers |

Python ROS log prefixes include `service.name`, `service.version`, `service.instance.id`, `trace_id`, and `span_id` while a span is active. The Collector parses those prefixes into log attributes; the Elasticsearch ingest pipeline promotes them to top-level dotted fields so logs can be filtered beside traces and metrics.

## Span Attributes

Use these attributes for low-cardinality state and routing context.

| Attribute | Type | Meaning | Cardinality |
|---|---|---|---|
| `ros.node.name` | string | ROS node that emitted the span | Low |
| `ros.topic.name` | string | ROS topic consumed or produced by the span | Low |
| `robot.dock.docked` | bool | Mobile base is docked | Low |
| `robot.charger.charging` | bool | Battery is charging | Low |
| `robot.charger.fault` | bool | Charger fault is active | Low |
| `robot.safety.emergency_switch_pressed` | bool | Emergency switch is pressed | Low |
| `robot.motor.relay_enabled` | bool | Motor relay is enabled | Low |
| `robot.motion.state` | int | Motion state enum from `MobileBaseStatus` | Low |
| `pipeline.latency` | double | Time from `gpio_node` receipt to aggregation, in seconds | Medium |

Numeric robot readings are intentionally not attached to every span. They change frequently and are better represented as metrics.

## Metrics

Instrument names use OpenTelemetry-style dot-delimited namespaces. Units live on the instrument metadata; the OpenTelemetry Collector Prometheus exporter normalizes dots to underscores, adds the configured `ros1_otel_` namespace, and appends unit or counter suffixes where appropriate.

| Instrument name | Prometheus name | Unit | Producer |
|---|---|---|---|
| `robot.battery.voltage` | `ros1_otel_robot_battery_voltage_volts` | V | `gpio_node` |
| `robot.battery.charge` | `ros1_otel_robot_battery_charge_percent` | % | `gpio_node` |
| `robot.charger.current` | `ros1_otel_robot_charger_current_amperes` | A | `gpio_node` |
| `robot.pcb.temperature` | `ros1_otel_robot_pcb_temperature_celsius` | Cel | `gpio_node` |
| `ros.node.heartbeat.time` | `ros1_otel_ros_node_heartbeat_time_seconds` | s | Python helper |
| `ros.service.request` | `ros1_otel_ros_service_request_total` | count | Python helper |
| `ros.service.request.duration` | `ros1_otel_ros_service_request_duration_seconds` | s | Python helper |
| `robot.charger.decision` | `ros1_otel_robot_charger_decision_total` | count | `charge_control` |
| `rpc.client.failures` | `ros1_otel_rpc_client_failures_total` | count | `grpc_client` |
| `pipeline.latency` | `ros1_otel_pipeline_latency_seconds` | s | `monitoring_aggregator` |
| `pipeline.message` | `ros1_otel_pipeline_message_total` | count | `monitoring_aggregator` |

## Rule Of Thumb

- Put booleans, enums, topic names, node names, and error states on spans.
- Put frequently changing numeric robot readings in metrics.
- Avoid unique per-message values on spans unless a bounded debugging workflow explicitly needs them.
