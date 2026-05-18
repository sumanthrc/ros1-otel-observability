#!/usr/bin/env python3
import sys

import actionlib
import rospy

import ros_opentelemetry_py as otel
from ros_opentelemetry_examples.msg import TelemetryActionAction, TelemetryActionGoal


def main() -> int:
    run_id = sys.argv[1] if len(sys.argv) > 1 else "manual-action"
    rospy.init_node("ros1_otel_action_client", anonymous=True)
    otel.setup_tracer("ros1_otel_action_client")
    otel.record_node_heartbeat("ros1_otel_action_client")

    client = actionlib.SimpleActionClient("/telemetry_action", TelemetryActionAction)
    if not client.wait_for_server(rospy.Duration(20)):
        rospy.logerr("Telemetry action server unavailable run_id=%s", run_id)
        return 1

    tracer = otel.get_tracer("ros1_otel_action_client")
    with tracer.start_as_current_span("telemetry_action client") as span:
        span.set_attribute("run_id", run_id)
        span.set_attribute("ros.action", "/telemetry_action")
        goal = TelemetryActionGoal(
            run_id=run_id,
            sent_at=rospy.Time.now(),
            trace_metadata=otel.inject_trace_context(),
        )
        client.send_goal(goal)
        if not client.wait_for_result(rospy.Duration(20)):
            rospy.logerr("Telemetry action timed out run_id=%s", run_id)
            otel.force_flush()
            return 1
        result = client.get_result()
        if not result.success:
            rospy.logerr("Telemetry action failed run_id=%s", run_id)
            otel.force_flush()
            return 1
        rospy.loginfo(
            "%sTelemetry action succeeded run_id=%s",
            otel.trace_prefix(),
            result.run_id,
        )

    rospy.sleep(0.5)
    otel.force_flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
