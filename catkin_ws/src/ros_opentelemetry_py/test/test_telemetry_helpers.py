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


TRACE_ID = 0x1234567890ABCDEF1234567890ABCDEF
SPAN_ID = 0x1234567890ABCDEF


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
        == "[trace_id=1234567890abcdef1234567890abcdef "
        "span_id=1234567890abcdef] "
    )
    assert re.fullmatch(
        r"\[trace_id=[0-9a-f]{32} span_id=[0-9a-f]{16}\] ", prefix
    )


def test_trace_prefix_is_empty_without_active_span():
    assert otel.trace_prefix() == ""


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

    with mock.patch.object(otel, "_component_name", "ros1_otel_bag_replayer"):
        with mock.patch.object(otel.request, "urlopen", fake_urlopen):
            with use_span(NonRecordingSpan(_span_context()), end_on_exit=False):
                otel.emit_log("Bag topic message published payload_hash=abc123")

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
    failure_counter = _FakeCounter()
    with mock.patch.object(otel, "_request_counter", counter):
        with mock.patch.object(otel, "_bag_topic_failure_counter", failure_counter):
            otel._last_latency.clear()
            otel._heartbeat.clear()
            otel.record_service_request("/telemetry_echo", "ok")
            otel.record_service_latency("/telemetry_echo", 0.125)
            otel.record_node_heartbeat("ros1_otel_service_client")
            otel.record_bag_topic_failure(
                "/tmp/example.bag",
                "/status/base_status",
                "/telemetry_bag/status/base_status",
                "validation",
            )

    assert counter.calls == [
        (1, {"service": "/telemetry_echo", "status": "ok"})
    ]
    assert failure_counter.calls == [
        (
            1,
            {
                "bag_path": "/tmp/example.bag",
                "original_topic": "/status/base_status",
                "instrumented_topic": "/telemetry_bag/status/base_status",
                "failure_type": "validation",
            },
        )
    ]
    assert otel._last_latency == {"/telemetry_echo": 0.125}
    assert set(otel._heartbeat) == {"ros1_otel_service_client"}
    assert otel._heartbeat["ros1_otel_service_client"] > 0


def test_setup_tracer_creates_expected_service_metric_names():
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

    with mock.patch.object(otel, "_tracer", None), mock.patch.object(
        otel, "_meter_provider", None
    ), mock.patch.object(
        otel.trace, "get_tracer_provider", lambda: FakeTraceProvider()
    ), mock.patch.object(
        otel.trace, "get_tracer", lambda component_name: object()
    ), mock.patch.object(
        otel, "TracerProvider", FakeTraceProvider
    ), mock.patch.object(
        otel, "OTLPMetricExporter", FakeExporter
    ), mock.patch.object(
        otel, "PeriodicExportingMetricReader", FakeReader
    ), mock.patch.object(
        otel, "MeterProvider", FakeMeterProvider
    ), mock.patch.object(
        otel.metrics, "set_meter_provider", lambda provider: None
    ), mock.patch.object(
        otel.metrics, "get_meter", lambda component_name: FakeMeter()
    ):
        otel.setup_tracer("ros1_otel_service_client", "http://collector:4318")

    assert ("counter", "ros_service_requests", None) in created
    assert ("counter", "rosbag_replay_messages", None) in created
    assert ("counter", "rosbag_replay_failures", None) in created
    assert ("gauge", "rosbag_replay_duration_seconds", "s") in created
    assert ("gauge", "rosbag_replay_processing_latency_seconds", "s") in created
    assert ("gauge", "ros_service_latency_seconds", "s") in created
    assert ("gauge", "ros_node_heartbeat_unixtime", None) in created
