#!/usr/bin/env python3
import sys
import time

import rospy

import ros_opentelemetry_py as otel
from ros_opentelemetry_examples.msg import TelemetryTopic


def main() -> int:
    run_id = sys.argv[1] if len(sys.argv) > 1 else "manual-topic"
    rospy.init_node("ros1_otel_topic_publisher", anonymous=True)
    otel.setup_tracer("ros1_otel_topic_publisher")
    otel.record_node_heartbeat("ros1_otel_topic_publisher")

    publisher = rospy.Publisher("/telemetry_topic", TelemetryTopic, queue_size=1)
    deadline = time.monotonic() + 20.0
    while publisher.get_num_connections() == 0 and time.monotonic() < deadline:
        if rospy.is_shutdown():
            return 1
        rospy.sleep(0.1)

    if publisher.get_num_connections() == 0:
        rospy.logerr("No subscribers connected for /telemetry_topic run_id=%s", run_id)
        return 1

    tracer = otel.get_tracer("ros1_otel_topic_publisher")
    with tracer.start_as_current_span("telemetry_topic publisher") as span:
        span.set_attribute("run_id", run_id)
        span.set_attribute("ros.topic", "/telemetry_topic")
        message = TelemetryTopic(
            run_id=run_id,
            sent_at=rospy.Time.now(),
            trace_metadata=otel.inject_trace_context(),
        )
        publisher.publish(message)
        rospy.loginfo(
            "%sTelemetry topic published run_id=%s",
            otel.trace_prefix(),
            run_id,
        )

    rospy.sleep(0.5)
    otel.force_flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
