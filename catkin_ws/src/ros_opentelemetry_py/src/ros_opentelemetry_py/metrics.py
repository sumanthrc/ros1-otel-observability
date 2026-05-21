"""Metric instruments and recording helpers for ROS 1 telemetry."""

import time
from typing import Dict, Optional

from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader

from ros_opentelemetry_py import attributes as attr
from ros_opentelemetry_py.config import endpoint, exporter_kwargs


meter_provider = None
request_counter = None
last_latency: Dict[str, float] = {}
heartbeat: Dict[str, float] = {}


def setup_metrics(
    component_name: str,
    resource,
    otlp_endpoint: Optional[str] = None,
    exporter_timeout_seconds: Optional[float] = None,
) -> None:
    global meter_provider, request_counter
    if meter_provider is not None:
        return

    reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(
            **exporter_kwargs(
                endpoint("metrics", otlp_endpoint), exporter_timeout_seconds
            )
        ),
        export_interval_millis=1000,
    )
    meter_provider = MeterProvider(resource=resource, metric_readers=[reader])
    metrics.set_meter_provider(meter_provider)
    meter = metrics.get_meter(component_name)
    request_counter = meter.create_counter(attr.ROS_SERVICE_REQUESTS_METRIC)
    meter.create_observable_gauge(
        attr.ROS_SERVICE_LATENCY_METRIC,
        callbacks=[
            lambda _options: [
                metrics.Observation(value, {"service": service})
                for service, value in last_latency.items()
            ]
        ],
        unit="s",
    )
    meter.create_observable_gauge(
        attr.NODE_HEARTBEAT_METRIC,
        callbacks=[
            lambda _options: [
                metrics.Observation(value, {"node": node})
                for node, value in heartbeat.items()
            ]
        ],
        unit="s",
    )


def record_service_request(service: str, status: str) -> None:
    if request_counter is not None:
        request_counter.add(1, {"service": service, "status": status})


def record_service_latency(service: str, latency_seconds: float) -> None:
    last_latency[service] = latency_seconds


def record_node_heartbeat(node: str) -> None:
    heartbeat[node] = time.time()


def force_flush() -> None:
    if meter_provider is not None:
        meter_provider.force_flush()
