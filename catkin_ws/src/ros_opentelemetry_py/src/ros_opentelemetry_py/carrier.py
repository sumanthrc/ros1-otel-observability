"""ROS message carrier utilities for W3C trace context."""

from dataclasses import dataclass
from typing import Dict, List

from opentelemetry import propagate


@dataclass
class KeyValue:
    key: str
    value: str


@dataclass
class TraceMetadata:
    context: List[KeyValue]


def inject_trace_context() -> TraceMetadata:
    carrier: Dict[str, str] = {}
    propagate.inject(carrier)
    return TraceMetadata(
        context=[KeyValue(key=key, value=value) for key, value in carrier.items()]
    )


def extract_trace_context(trace_context):
    carrier = {item.key: item.value for item in trace_context.context}
    return propagate.extract(carrier)
