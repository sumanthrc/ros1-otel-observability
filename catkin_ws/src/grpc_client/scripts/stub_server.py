#!/usr/bin/env python3
"""gRPC stub server for the RobotTelemetry service.

Extracts the traceparent injected by grpc_client into the gRPC metadata,
creates a child span (server-side), and returns OK — exactly the same
extract→attach→span pattern used by charge_control and health_monitor
on the ROS side, just sourcing context from gRPC metadata instead of
a ROS message field.
"""
import os
import signal
import sys
from concurrent import futures
from typing import Dict

# Generated stubs live in the same scripts/ directory.
sys.path.insert(0, os.path.dirname(__file__))

import grpc
from opentelemetry import propagate, trace
from opentelemetry.context import attach, detach

import ros_opentelemetry_py as otel_py
from ros_opentelemetry_py import attributes as attr
import telemetry_pb2
import telemetry_pb2_grpc

NODE_ID = "grpc_stub_server"
PORT = int(os.environ.get("GRPC_STUB_PORT", "50051"))


class RobotTelemetryServicer(telemetry_pb2_grpc.RobotTelemetryServicer):
    def SendBaseStatus(self, request, context):
        # Extract trace context from gRPC metadata — same idea as
        # otel_py.extract_trace_context(msg.trace_metadata) on the ROS side,
        # but the carrier is gRPC invocation metadata instead of a ROS field.
        carrier: Dict[str, str] = dict(context.invocation_metadata())
        parent_ctx = propagate.extract(carrier)

        tracer = otel_py.get_tracer(NODE_ID)
        token = attach(parent_ctx)
        try:
            with tracer.start_as_current_span(
                "stub_server::handle_base_status",
                kind=trace.SpanKind.SERVER,
            ) as span:
                span.set_attribute("rpc.system", "grpc")
                span.set_attribute("rpc.service", "telemetry.RobotTelemetry")
                span.set_attribute("rpc.method", "SendBaseStatus")
                span.set_attribute(attr.ROS_NODE_NAME, request.node_id)
                span.set_attribute(attr.ROBOT_CHARGER_FAULT, request.charger_fault)
                span.set_attribute(
                    attr.ROBOT_SAFETY_ESTOP, request.emergency_switch_pressed
                )

                print(
                    f"[stub_server] node_id={request.node_id!r} "
                    f"battery={request.battery_voltage:.2f}V "
                    f"charge={request.battery_charge_percentage:.1f}%",
                    flush=True,
                )
                return telemetry_pb2.BaseStatusResponse(status="OK", message="received")
        finally:
            detach(token)


def main() -> None:
    otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "")
    otel_py.setup_tracer(NODE_ID, otlp_endpoint or None)

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    telemetry_pb2_grpc.add_RobotTelemetryServicer_to_server(
        RobotTelemetryServicer(), server
    )
    server.add_insecure_port(f"[::]:{PORT}")
    server.start()
    print(f"[stub_server] listening on port {PORT}", flush=True)

    def _stop(sig, _frame):
        print(f"[stub_server] shutting down (signal {sig})", flush=True)
        otel_py.force_flush()
        server.stop(grace=2).wait()
        sys.exit(0)

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    server.wait_for_termination()


if __name__ == "__main__":
    main()
