"""Configuration helpers shared by telemetry signals."""

import os
from typing import Optional


def exporter_kwargs(endpoint: str, timeout_seconds: Optional[float]) -> dict:
    kwargs = {"endpoint": endpoint}
    if timeout_seconds is not None:
        kwargs["timeout"] = timeout_seconds
    return kwargs


def endpoint(signal: str, otlp_endpoint: Optional[str]) -> str:
    env_name = f"OTEL_EXPORTER_OTLP_{signal.upper()}_ENDPOINT"
    if os.environ.get(env_name):
        return os.environ[env_name]
    base = otlp_endpoint or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if base:
        return f"{base.rstrip('/')}/v1/{signal}"
    return f"http://otel-collector:4318/v1/{signal}"
