"""Tracer setup and flush helpers for ROS 1 telemetry."""

from typing import Optional

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from ros_opentelemetry_py import state
from ros_opentelemetry_py.config import endpoint, exporter_kwargs
from ros_opentelemetry_py.metrics import force_flush as force_flush_metrics
from ros_opentelemetry_py.metrics import setup_metrics
from ros_opentelemetry_py.resource import resource_attributes


tracer = None


def setup_tracer(
    component_name: str,
    otlp_endpoint: Optional[str] = None,
    exporter_timeout_seconds: Optional[float] = None,
) -> None:
    global tracer
    attributes = resource_attributes(component_name)
    state.configure_component(
        component_name,
        attributes["service.version"],
        attributes["service.instance.id"],
    )

    resource = Resource.create(attributes)

    if not isinstance(trace.get_tracer_provider(), TracerProvider):
        trace_provider = TracerProvider(resource=resource)
        trace_provider.add_span_processor(
            BatchSpanProcessor(
                OTLPSpanExporter(
                    **exporter_kwargs(
                        endpoint("traces", otlp_endpoint), exporter_timeout_seconds
                    )
                )
            )
        )
        trace.set_tracer_provider(trace_provider)
    tracer = trace.get_tracer(component_name)
    setup_metrics(component_name, resource, otlp_endpoint, exporter_timeout_seconds)


def get_tracer(component_name: str = "ros1_otel") -> trace.Tracer:
    if tracer is None:
        setup_tracer(component_name)
    return tracer


def force_flush() -> None:
    provider = trace.get_tracer_provider()
    if hasattr(provider, "force_flush"):
        provider.force_flush()
    force_flush_metrics()
