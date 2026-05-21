#!/usr/bin/env python3
"""grpc_client — child span node (real gRPC call to stub server).

Extracts trace context from MonitoredStatus, opens a CHILD span, then
makes a real gRPC call to the local stub server so the span captures
actual network/connection timing instead of a simulated sleep.
"""
import os
import sys

# Generated stubs live in the same scripts/ directory.
sys.path.insert(0, os.path.dirname(__file__))

from typing import Dict

import grpc
import rospy
from opentelemetry import metrics, propagate, trace
from opentelemetry.context import attach, detach

from ros1_otel_pipeline_msgs.msg import MonitoredStatus

import ros_opentelemetry_py as otel_py
from ros_opentelemetry_py import attributes as attr
import telemetry_pb2
import telemetry_pb2_grpc


class _TraceInjectorInterceptor(grpc.UnaryUnaryClientInterceptor):
    """Injects the active OTel span's traceparent into outgoing gRPC metadata."""

    def intercept_unary_unary(self, continuation, client_call_details, request):
        carrier: Dict[str, str] = {}
        propagate.inject(carrier)
        metadata = list(client_call_details.metadata or [])
        metadata.extend(carrier.items())
        new_details = client_call_details._replace(metadata=metadata)
        return continuation(new_details, request)

NODE_ID = "grpc_client"
INPUT_TOPIC = "/monitored/base_status"

_GRPC_HOST = os.environ.get("GRPC_STUB_HOST", "localhost")
_GRPC_PORT = int(os.environ.get("GRPC_STUB_PORT", "50051"))
_GRPC_TIMEOUT_S = float(os.environ.get("GRPC_CALL_TIMEOUT_S", "5.0"))

_channel: grpc.Channel = None
_stub: telemetry_pb2_grpc.RobotTelemetryStub = None

_send_duration = None
_failures_counter = None
_loginfo = otel_py.wrap_logger(rospy.loginfo)
_logerr = otel_py.wrap_logger(rospy.logerr)


def _callback(msg: MonitoredStatus) -> None:
    parent_ctx = otel_py.extract_trace_context(msg.trace_metadata)
    tracer = otel_py.get_tracer(NODE_ID)

    token = attach(parent_ctx)
    try:
        with tracer.start_as_current_span(
            "grpc_client::send_to_cloud",
            kind=trace.SpanKind.CLIENT,
        ) as span:
            p = msg.payload
            request = telemetry_pb2.BaseStatusRequest(
                battery_voltage=p.battery_voltage,
                battery_charge_percentage=p.battery_charge_percentage,
                charge_current=p.charge_current,
                docked=p.docked,
                charging=p.charging,
                charger_fault=p.charger_fault,
                emergency_switch_pressed=p.emergency_switch_pressed,
                motor_relay_enabled=p.motor_relay_enabled,
                motion_state=int(p.motion_state),
                pcb_temperature=p.pcb_temperature,
                node_id=msg.node_id,
                received_at=msg.received_at,
            )

            span.set_attribute("rpc.system", "grpc")
            span.set_attribute("rpc.service", "telemetry.RobotTelemetry")
            span.set_attribute("rpc.method", "SendBaseStatus")
            span.set_attribute("server.address", _GRPC_HOST)
            span.set_attribute("server.port", _GRPC_PORT)

            try:
                response = _stub.SendBaseStatus(request, timeout=_GRPC_TIMEOUT_S)
                span.set_attribute("rpc.grpc.status_code", 0)  # OK
                span.set_attribute("response.status", response.status)
                _loginfo(
                    "[%s] sent seq=%s grpc_status=%s",
                    NODE_ID,
                    p.header.seq,
                    response.status,
                )
            except grpc.RpcError as exc:
                code = exc.code()
                span.set_attribute("rpc.grpc.status_code", code.value[0])
                span.set_status(
                    trace.Status(trace.StatusCode.ERROR, exc.details())
                )
                if _failures_counter is not None:
                    _failures_counter.add(1, {"reason": code.name})
                _logerr(
                    "[%s] failed seq=%s grpc_code=%s details=%s",
                    NODE_ID,
                    p.header.seq,
                    code.name,
                    exc.details(),
                )

            otel_py.record_node_heartbeat(NODE_ID)
    finally:
        detach(token)


def main() -> None:
    rospy.init_node(NODE_ID, anonymous=False)

    otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "")
    otel_py.setup_tracer(NODE_ID, otlp_endpoint or None)

    meter = metrics.get_meter(NODE_ID)
    global _send_duration, _failures_counter
    _failures_counter = meter.create_counter(
        attr.GRPC_FAILURES_METRIC,
        description="gRPC call failures by status code",
    )

    global _channel, _stub
    _channel = grpc.intercept_channel(
        grpc.insecure_channel(f"{_GRPC_HOST}:{_GRPC_PORT}"),
        _TraceInjectorInterceptor(),
    )
    _stub = telemetry_pb2_grpc.RobotTelemetryStub(_channel)

    # Block until the stub server is reachable so the first inbound
    # ROS message doesn't race the gRPC connect.
    try:
        grpc.channel_ready_future(_channel).result(timeout=10.0)
        _loginfo(f"[{NODE_ID}] connected to grpc://{_GRPC_HOST}:{_GRPC_PORT}")
    except grpc.FutureTimeoutError:
        _logerr(
            f"[{NODE_ID}] stub server at {_GRPC_HOST}:{_GRPC_PORT} not "
            "reachable within 10s — continuing; RPCs will fail until it appears"
        )

    rospy.Subscriber(INPUT_TOPIC, MonitoredStatus, _callback, queue_size=10)
    rospy.Timer(
        rospy.Duration(5.0),
        lambda _event: otel_py.record_node_heartbeat(NODE_ID),
    )
    _loginfo(
        f"[{NODE_ID}] ready — {INPUT_TOPIC} → grpc://{_GRPC_HOST}:{_GRPC_PORT}"
    )

    def _shutdown():
        otel_py.force_flush()
        _channel.close()

    rospy.on_shutdown(_shutdown)
    rospy.spin()


if __name__ == "__main__":
    main()
