"""OpenTelemetry helpers used by the rosbag telemetry replayer."""

import json
import os
import time
from typing import Dict, Optional
from urllib import request

from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import format_span_id, format_trace_id


_tracer = None
_meter_provider = None
_component_name = "ros1_otel_bag_replayer"
_bag_topic_counter = None
_bag_topic_failure_counter = None
_last_bag_replay_processing_latency: Dict[str, float] = {}
_last_bag_replay_duration: Dict[str, float] = {}
_heartbeat: Dict[str, float] = {}


def _exporter_kwargs(endpoint: str, timeout_seconds: Optional[float]) -> dict:
    kwargs = {"endpoint": endpoint}
    if timeout_seconds is not None:
        kwargs["timeout"] = timeout_seconds
    return kwargs


def _endpoint(signal: str, otlp_endpoint: Optional[str]) -> str:
    env_name = f"OTEL_EXPORTER_OTLP_{signal.upper()}_ENDPOINT"
    if os.environ.get(env_name):
        return os.environ[env_name]
    base = otlp_endpoint or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if base:
        return f"{base.rstrip('/')}/v1/{signal}"
    return f"http://otel-collector:4318/v1/{signal}"


def setup_tracer(
    component_name: str,
    otlp_endpoint: Optional[str] = None,
    exporter_timeout_seconds: Optional[float] = None,
) -> None:
    global _tracer, _meter_provider, _component_name
    global _bag_topic_counter, _bag_topic_failure_counter
    _component_name = component_name

    resource = Resource.create(
        {
            "service.name": component_name,
            "service.namespace": "ros1-otel",
        }
    )

    if not isinstance(trace.get_tracer_provider(), TracerProvider):
        trace_provider = TracerProvider(resource=resource)
        trace_provider.add_span_processor(
            BatchSpanProcessor(
                OTLPSpanExporter(
                    **_exporter_kwargs(
                        _endpoint("traces", otlp_endpoint), exporter_timeout_seconds
                    )
                )
            )
        )
        trace.set_tracer_provider(trace_provider)
    _tracer = trace.get_tracer(component_name)

    if _meter_provider is None:
        reader = PeriodicExportingMetricReader(
            OTLPMetricExporter(
                **_exporter_kwargs(
                    _endpoint("metrics", otlp_endpoint), exporter_timeout_seconds
                )
            ),
            export_interval_millis=1000,
        )
        _meter_provider = MeterProvider(resource=resource, metric_readers=[reader])
        metrics.set_meter_provider(_meter_provider)
        meter = metrics.get_meter(component_name)
        _bag_topic_counter = meter.create_counter("rosbag_replay_messages")
        _bag_topic_failure_counter = meter.create_counter("rosbag_replay_failures")
        meter.create_observable_gauge(
            "rosbag_replay_duration_seconds",
            callbacks=[
                lambda _options: [
                    metrics.Observation(
                        value,
                        {
                            "bag_path": key.split("\x1f", 2)[0],
                            "original_topic": key.split("\x1f", 2)[1],
                            "instrumented_topic": key.split("\x1f", 2)[2],
                        },
                    )
                    for key, value in _last_bag_replay_duration.items()
                ]
            ],
            unit="s",
        )
        meter.create_observable_gauge(
            "rosbag_replay_processing_latency_seconds",
            callbacks=[
                lambda _options: [
                    metrics.Observation(
                        value,
                        {
                            "bag_path": key.split("\x1f", 2)[0],
                            "original_topic": key.split("\x1f", 2)[1],
                            "instrumented_topic": key.split("\x1f", 2)[2],
                        },
                    )
                    for key, value in _last_bag_replay_processing_latency.items()
                ]
            ],
            unit="s",
        )
        meter.create_observable_gauge(
            "ros_node_heartbeat_unixtime",
            callbacks=[
                lambda _options: [
                    metrics.Observation(value, {"node": node})
                    for node, value in _heartbeat.items()
                ]
            ],
        )


def get_tracer(component_name: str = "ros1_otel_bag_replayer") -> trace.Tracer:
    if _tracer is None:
        setup_tracer(component_name)
    return _tracer


def emit_log(message, severity_text: str = "INFO") -> None:
    span_context = trace.get_current_span().get_span_context()
    body = message if isinstance(message, str) else json.dumps(message, sort_keys=True)
    log_record = {
        "timeUnixNano": str(time.time_ns()),
        "severityText": severity_text,
        "body": {"stringValue": body},
    }
    if span_context.is_valid:
        log_record["traceId"] = format_trace_id(span_context.trace_id)
        log_record["spanId"] = format_span_id(span_context.span_id)

    payload = {
        "resourceLogs": [
            {
                "resource": {
                    "attributes": [
                        {
                            "key": "service.name",
                            "value": {"stringValue": _component_name},
                        },
                        {
                            "key": "service.namespace",
                            "value": {"stringValue": "ros1-otel"},
                        },
                    ]
                },
                "scopeLogs": [
                    {
                        "scope": {"name": "ros_opentelemetry_examples.bag_replay"},
                        "logRecords": [log_record],
                    }
                ],
            }
        ]
    }
    data = json.dumps(payload).encode("utf-8")
    http_request = request.Request(
        _endpoint("logs", None),
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with request.urlopen(http_request, timeout=2):
        pass


def record_node_heartbeat(node: str) -> None:
    _heartbeat[node] = time.time()


def record_bag_topic_message(
    bag_path: str, original_topic: str, instrumented_topic: str, status: str
) -> None:
    if _bag_topic_counter is not None:
        _bag_topic_counter.add(
            1,
            {
                "bag_path": bag_path,
                "original_topic": original_topic,
                "instrumented_topic": instrumented_topic,
                "status": status,
            },
        )


def record_bag_topic_failure(
    bag_path: str,
    original_topic: str,
    instrumented_topic: str,
    failure_type: str,
    count: int = 1,
) -> None:
    if _bag_topic_failure_counter is not None:
        _bag_topic_failure_counter.add(
            count,
            {
                "bag_path": bag_path,
                "original_topic": original_topic,
                "instrumented_topic": instrumented_topic,
                "failure_type": failure_type,
            },
        )


def record_bag_topic_latency(
    bag_path: str,
    original_topic: str,
    instrumented_topic: str,
    latency_seconds: float,
) -> None:
    key = "\x1f".join([bag_path, original_topic, instrumented_topic])
    _last_bag_replay_processing_latency[key] = latency_seconds


def record_bag_replay_duration(
    bag_path: str,
    original_topic: str,
    instrumented_topic: str,
    duration_seconds: float,
) -> None:
    key = "\x1f".join([bag_path, original_topic, instrumented_topic])
    _last_bag_replay_duration[key] = duration_seconds


def force_flush() -> None:
    provider = trace.get_tracer_provider()
    if hasattr(provider, "force_flush"):
        provider.force_flush()
    if _meter_provider is not None:
        _meter_provider.force_flush()
