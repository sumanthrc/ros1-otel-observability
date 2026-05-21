"""Shared runtime identity for telemetry helper modules."""

component_name = "ros1_otel"
service_version = "0.1.0"
service_instance_id = "ros1_otel"


def configure_component(name: str, version: str, instance_id: str) -> None:
    global component_name, service_version, service_instance_id
    component_name = name
    service_version = version
    service_instance_id = instance_id
