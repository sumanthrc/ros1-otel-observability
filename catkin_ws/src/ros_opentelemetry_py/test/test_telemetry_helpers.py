import json
import re
from unittest import mock

from opentelemetry import trace
from opentelemetry.trace import (
    NonRecordingSpan,
    SpanContext,
    TraceFlags,
    TraceState,
    set_span_in_context,
    use_span,
)

import ros_opentelemetry_py as otel
from ros_opentelemetry_py import logs
from ros_opentelemetry_py import metrics as otel_metrics
from ros_opentelemetry_py import state
from ros_opentelemetry_py import attributes as attr
from ros_opentelemetry_py import tracing


TRACE_ID = 0x1234567890ABCDEF1234567890ABCDEF
SPAN_ID = 0x1234567890ABCDEF


def test_live_pipeline_attribute_schema_uses_standard_names():
    assert attr.ROS_TOPIC_NAME == "ros.topic.name"
    assert attr.ROS_NODE_NAME == "ros.node.name"

    assert attr.ROBOT_BATTERY_VOLTAGE == "robot.battery.voltage"
    assert attr.ROBOT_BATTERY_CHARGE == "robot.battery.charge"
    assert attr.ROBOT_CHARGER_CURRENT == "robot.charger.current"
    assert attr.ROBOT_CHARGER_CHARGING == "robot.charger.charging"
    assert attr.ROBOT_CHARGER_FAULT == "robot.charger.fault"
    assert attr.ROBOT_DOCK_DOCKED == "robot.dock.docked"
    assert attr.ROBOT_SAFETY_ESTOP == "robot.safety.emergency_switch_pressed"
    assert attr.ROBOT_MOTOR_RELAY_ENABLED == "robot.motor.relay_enabled"
    assert attr.ROBOT_MOTION_STATE == "robot.motion.state"
    assert attr.ROBOT_PCB_TEMPERATURE == "robot.pcb.temperature"
    assert attr.ROBOT_CHARGER_DECISION == "robot.charger.decision"

    span_attributes = set(attr.BASE_STATUS_SPAN_ATTRIBUTES)
    metric_names = set(attr.BASE_STATUS_METRIC_NAMES)

    assert attr.ROBOT_CHARGER_FAULT in span_attributes
    assert attr.ROBOT_SAFETY_ESTOP in span_attributes
    assert attr.ROBOT_CHARGER_CHARGING in span_attributes
    assert attr.ROBOT_DOCK_DOCKED in span_attributes
    assert attr.ROBOT_MOTION_STATE in span_attributes
    assert attr.ROBOT_BATTERY_VOLTAGE not in span_attributes
    assert attr.ROBOT_BATTERY_CHARGE not in span_attributes
    assert attr.ROBOT_CHARGER_CURRENT not in span_attributes
    assert attr.ROBOT_PCB_TEMPERATURE not in span_attributes

    assert metric_names == {
        "robot.battery.voltage",
        "robot.battery.charge",
        "robot.charger.current",
        "robot.pcb.temperature",
    }


def _span_context():
    return SpanContext(
        trace_id=TRACE_ID,
        span_id=SPAN_ID,
        is_remote=False,
        trace_flags=TraceFlags(TraceFlags.SAMPLED),
        trace_state=TraceState(),
    )


def test_inject_extract_trace_context_round_trips_w3c_traceparent():
    with use_span(NonRecordingSpan(_span_context()), end_on_exit=False):
        metadata = otel.inject_trace_context()

    carrier = {item.key: item.value for item in metadata.context}
    assert carrier == {
        "traceparent": "00-1234567890abcdef1234567890abcdef-1234567890abcdef-01"
    }

    extracted = otel.extract_trace_context(metadata)
    extracted_span = trace.get_current_span(extracted).get_span_context()
    assert extracted_span.trace_id == TRACE_ID
    assert extracted_span.span_id == SPAN_ID
    assert extracted_span.is_remote


def test_trace_prefix_formats_active_span_ids():
    with use_span(NonRecordingSpan(_span_context()), end_on_exit=False):
        prefix = otel.trace_prefix()

    assert (
        prefix
        == "[service.name=ros1_otel service.version=0.1.0 "
        "service.instance.id=ros1_otel "
        "trace_id=1234567890abcdef1234567890abcdef "
        "span_id=1234567890abcdef] "
    )
    assert re.fullmatch(
        r"\[service\.name=\S+ service\.version=\S+ service\.instance\.id=\S+ "
        r"trace_id=[0-9a-f]{32} span_id=[0-9a-f]{16}\] ",
        prefix,
    )


def test_trace_prefix_is_empty_without_active_span():
    assert otel.trace_prefix() == ""


def test_wrap_logger_prefixes_ros_logs_inside_active_span():
    calls = []

    def fake_ros_logger(message, *args):
        calls.append((message, args))

    traced_loginfo = otel.wrap_logger(fake_ros_logger)
    with use_span(NonRecordingSpan(_span_context()), end_on_exit=False):
        traced_loginfo("published seq=%s", 42)

    assert calls == [
        (
            "[service.name=ros1_otel service.version=0.1.0 "
            "service.instance.id=ros1_otel trace_id=1234567890abcdef1234567890abcdef "
            "span_id=1234567890abcdef] published seq=%s",
            (42,),
        )
    ]


def test_wrap_logger_leaves_startup_logs_plain_without_active_span():
    calls = []

    def fake_ros_logger(message, *args):
        calls.append((message, args))

    traced_loginfo = otel.wrap_logger(fake_ros_logger)
    traced_loginfo("ready")

    assert calls == [("ready", ())]


def test_emit_log_posts_otlp_log_record_with_trace_context():
    requests = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def fake_urlopen(http_request, timeout=None):
        requests.append((http_request, timeout))
        return FakeResponse()

    state.configure_component(
        "ros1_otel_bag_replayer",
        "2.0.0",
        "robot-01/ros1_otel_bag_replayer",
    )
    try:
        with mock.patch.object(logs.request, "urlopen", fake_urlopen):
            with use_span(NonRecordingSpan(_span_context()), end_on_exit=False):
                otel.emit_log("Bag topic message published payload_hash=abc123")
    finally:
        state.configure_component("ros1_otel", "0.1.0", "ros1_otel")

    assert len(requests) == 1
    http_request, timeout = requests[0]
    assert http_request.full_url == "http://otel-collector:4318/v1/logs"
    assert timeout == 2
    payload = json.loads(http_request.data.decode("utf-8"))
    resource_log = payload["resourceLogs"][0]
    attributes = {
        item["key"]: item["value"]["stringValue"]
        for item in resource_log["resource"]["attributes"]
    }
    log_record = resource_log["scopeLogs"][0]["logRecords"][0]

    assert attributes["service.name"] == "ros1_otel_bag_replayer"
    assert attributes["service.namespace"] == "ros1-otel"
    assert attributes["service.version"] == "2.0.0"
    assert attributes["service.instance.id"] == "robot-01/ros1_otel_bag_replayer"
    assert log_record["traceId"] == "1234567890abcdef1234567890abcdef"
    assert log_record["spanId"] == "1234567890abcdef"
    assert (
        log_record["body"]["stringValue"]
        == "Bag topic message published payload_hash=abc123"
    )


class _FakeCounter:
    def __init__(self):
        self.calls = []

    def add(self, value, attributes):
        self.calls.append((value, attributes))


def test_service_metric_helpers_use_expected_labels():
    counter = _FakeCounter()
    with mock.patch.object(otel_metrics, "request_counter", counter):
        otel_metrics.last_latency.clear()
        otel_metrics.heartbeat.clear()
        otel.record_service_request("/telemetry_echo", "ok")
        otel.record_service_latency("/telemetry_echo", 0.125)
        otel.record_node_heartbeat("ros1_otel_service_client")

    assert counter.calls == [
        (1, {"service": "/telemetry_echo", "status": "ok"})
    ]
    assert otel_metrics.last_latency == {"/telemetry_echo": 0.125}
    assert set(otel_metrics.heartbeat) == {"ros1_otel_service_client"}
    assert otel_metrics.heartbeat["ros1_otel_service_client"] > 0


def test_setup_tracer_creates_expected_live_pipeline_metric_names():
    created = []

    class FakeTraceProvider:
        def force_flush(self):
            return True

    class FakeExporter:
        def __init__(self, endpoint):
            self.endpoint = endpoint

    class FakeReader:
        def __init__(self, exporter, export_interval_millis=None):
            self.exporter = exporter
            self.export_interval_millis = export_interval_millis

    class FakeMeter:
        def create_counter(self, name):
            created.append(("counter", name, None))
            return _FakeCounter()

        def create_observable_gauge(self, name, callbacks=None, unit=None):
            created.append(("gauge", name, unit))
            return object()

    class FakeMeterProvider:
        def __init__(self, resource=None, metric_readers=None):
            self.resource = resource
            self.metric_readers = metric_readers

        def force_flush(self):
            return True

    resources = []

    def fake_resource_create(attributes):
        resources.append(attributes)
        return attributes

    with mock.patch.object(tracing, "tracer", None), mock.patch.object(
        otel_metrics, "meter_provider", None
    ), mock.patch.dict(
        "os.environ",
        {
            "ROS_OTEL_SERVICE_VERSION": "9.8.7",
            "ROS_OTEL_SERVICE_INSTANCE_ID": "robot-01/ros1_otel_service_client",
        },
    ), mock.patch.object(
        tracing.trace, "get_tracer_provider", lambda: FakeTraceProvider()
    ), mock.patch.object(
        tracing.trace, "get_tracer", lambda component_name: object()
    ), mock.patch.object(
        tracing, "TracerProvider", FakeTraceProvider
    ), mock.patch.object(
        otel_metrics, "OTLPMetricExporter", FakeExporter
    ), mock.patch.object(
        otel_metrics, "PeriodicExportingMetricReader", FakeReader
    ), mock.patch.object(
        otel_metrics, "MeterProvider", FakeMeterProvider
    ), mock.patch.object(
        tracing.Resource, "create", fake_resource_create
    ), mock.patch.object(
        otel_metrics.metrics, "set_meter_provider", lambda provider: None
    ), mock.patch.object(
        otel_metrics.metrics, "get_meter", lambda component_name: FakeMeter()
    ):
        otel.setup_tracer("ros1_otel_service_client", "http://collector:4318")

    assert ("counter", "ros.service.request", None) in created
    assert ("gauge", "ros.service.request.duration", "s") in created
    assert ("gauge", "ros.node.heartbeat.time", "s") in created
    assert not any("rosbag_replay" in name for _kind, name, _unit in created)
    assert resources == [
        {
            "service.name": "ros1_otel_service_client",
            "service.namespace": "ros1-otel",
            "service.version": "9.8.7",
            "service.instance.id": "robot-01/ros1_otel_service_client",
        }
    ]
