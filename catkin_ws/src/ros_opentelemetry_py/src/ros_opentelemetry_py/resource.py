"""OpenTelemetry resource identity for ROS 1 telemetry components."""

import os
import socket
from typing import Dict


SERVICE_NAMESPACE = "ros1-otel"
DEFAULT_SERVICE_VERSION = "0.1.0"


def resource_attributes(component_name: str) -> Dict[str, str]:
    version = (
        os.environ.get("ROS_OTEL_SERVICE_VERSION")
        or os.environ.get("OTEL_SERVICE_VERSION")
        or DEFAULT_SERVICE_VERSION
    )
    instance_id = (
        os.environ.get("ROS_OTEL_SERVICE_INSTANCE_ID")
        or os.environ.get("OTEL_SERVICE_INSTANCE_ID")
        or f"{socket.gethostname()}/{component_name}"
    )
    return {
        "service.name": component_name,
        "service.namespace": SERVICE_NAMESPACE,
        "service.version": version,
        "service.instance.id": instance_id,
    }
