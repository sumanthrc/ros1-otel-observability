#!/usr/bin/env python3
import sys
import time

import rospy

import ros_opentelemetry_py as otel
from ros_opentelemetry_examples.srv import TelemetryEcho, TelemetryEchoRequest


def main() -> int:
    run_id = sys.argv[1] if len(sys.argv) > 1 else "manual"
    rospy.init_node("ros1_otel_service_client", anonymous=True)
    otel.setup_tracer("ros1_otel_service_client")
    otel.record_node_heartbeat("ros1_otel_service_client")
    rospy.wait_for_service("/telemetry_echo", timeout=20)
    telemetry_echo = rospy.ServiceProxy("/telemetry_echo", TelemetryEcho)

    tracer = otel.get_tracer("ros1_otel_service_client")
    with tracer.start_as_current_span("telemetry_echo client") as span:
        span.set_attribute("run_id", run_id)
        span.set_attribute("ros.service", "/telemetry_echo")
        request = TelemetryEchoRequest(
            run_id=run_id, trace_metadata=otel.inject_trace_context()
        )
        start = time.monotonic()
        try:
            response = telemetry_echo(request)
        except Exception:
            elapsed = time.monotonic() - start
            otel.record_service_request("/telemetry_echo", "error")
            otel.record_service_latency("/telemetry_echo", elapsed)
            raise

        elapsed = time.monotonic() - start
        status = "ok" if response.success else "error"
        otel.record_service_request("/telemetry_echo", status)
        otel.record_service_latency("/telemetry_echo", elapsed)
        if not response.success:
            rospy.logerr("Telemetry echo failed for run_id=%s", run_id)
            otel.force_flush()
            return 1
        rospy.loginfo(
            "%sTelemetry echo succeeded for run_id=%s",
            otel.trace_prefix(),
            response.run_id,
        )

    otel.force_flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
