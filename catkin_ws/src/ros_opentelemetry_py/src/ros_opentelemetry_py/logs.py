"""Trace-correlated ROS and OTLP log helpers."""

import json
import time
from urllib import request

from opentelemetry import trace
from opentelemetry.trace import format_span_id, format_trace_id

from ros_opentelemetry_py import state
from ros_opentelemetry_py.config import endpoint
from ros_opentelemetry_py.resource import SERVICE_NAMESPACE


def trace_prefix() -> str:
    span_context = trace.get_current_span().get_span_context()
    if not span_context.is_valid:
        return ""
    return (
        f"[service.name={state.component_name} "
        f"service.version={state.service_version} "
        f"service.instance.id={state.service_instance_id} "
        f"trace_id={format_trace_id(span_context.trace_id)} "
        f"span_id={format_span_id(span_context.span_id)}] "
    )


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
                            "key": key,
                            "value": {"stringValue": value},
                        }
                        for key, value in {
                            "service.name": state.component_name,
                            "service.namespace": SERVICE_NAMESPACE,
                            "service.version": state.service_version,
                            "service.instance.id": state.service_instance_id,
                        }.items()
                    ]
                },
                "scopeLogs": [
                    {
                        "scope": {"name": "ros_opentelemetry_py"},
                        "logRecords": [log_record],
                    }
                ],
            }
        ]
    }
    data = json.dumps(payload).encode("utf-8")
    http_request = request.Request(
        endpoint("logs", None),
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with request.urlopen(http_request, timeout=2):
        pass


def wrap_logger(ros_logger):
    def log_with_trace(message: str, *args) -> None:
        ros_logger(trace_prefix() + message, *args)

    return log_with_trace
