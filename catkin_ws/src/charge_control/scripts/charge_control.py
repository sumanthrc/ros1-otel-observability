#!/usr/bin/env python3
"""charge_control — child span node.

Subscribes to /monitored/base_status, extracts trace context, evaluates
charging state, and marks the span ERROR on charger_fault or low voltage.
"""
import os

import rospy
from opentelemetry import metrics, trace

from ros1_otel_pipeline_msgs.msg import MonitoredStatus

import ros_opentelemetry_py as otel_py
from ros_opentelemetry_py import attributes as attr

NODE_ID = "charge_control"
INPUT_TOPIC = "/monitored/base_status"
LOW_VOLTAGE_THRESHOLD_V = float(os.environ.get("CHARGE_LOW_VOLTAGE_V", "22.0"))

_decisions_counter = None
_loginfo = otel_py.wrap_logger(rospy.loginfo)


def _decide(msg: MonitoredStatus) -> str:
    p = msg.payload
    if p.charger_fault:
        return "fault"
    if p.docked and not p.charging and p.battery_charge_percentage < 90.0:
        return "start"
    if p.charging and p.battery_charge_percentage >= 95.0:
        return "stop"
    return "no_action"


def _callback(msg: MonitoredStatus) -> None:
    parent_ctx = otel_py.extract_trace_context(msg.trace_metadata)
    tracer = otel_py.get_tracer(NODE_ID)

    from opentelemetry.context import attach, detach
    token = attach(parent_ctx)
    try:
        with tracer.start_as_current_span(
            "charge_control::evaluate_charge_state",
            kind=trace.SpanKind.CONSUMER,
        ) as span:
            p = msg.payload
            decision = _decide(msg)

            span.set_attribute(attr.ROS_NODE_NAME, NODE_ID)
            span.set_attribute(attr.ROS_TOPIC_NAME, INPUT_TOPIC)
            span.set_attribute(attr.ROBOT_DOCK_DOCKED, p.docked)
            span.set_attribute(attr.ROBOT_CHARGER_CHARGING, p.charging)
            span.set_attribute(attr.ROBOT_CHARGER_FAULT, p.charger_fault)
            span.set_attribute(attr.ROBOT_CHARGER_DECISION, decision)

            if p.charger_fault:
                span.set_status(
                    trace.Status(trace.StatusCode.ERROR, "charger_fault=True")
                )
            elif p.battery_voltage < LOW_VOLTAGE_THRESHOLD_V:
                span.set_status(
                    trace.Status(
                        trace.StatusCode.ERROR,
                        f"battery_voltage={p.battery_voltage:.2f}V below threshold",
                    )
                )

            if _decisions_counter is not None:
                _decisions_counter.add(1, {attr.ROBOT_CHARGER_DECISION: decision})

            _loginfo(
                "[%s] decision=%s seq=%s charge=%.1f%% voltage=%.2fV",
                NODE_ID,
                decision,
                p.header.seq,
                p.battery_charge_percentage,
                p.battery_voltage,
            )
            otel_py.record_node_heartbeat(NODE_ID)
    finally:
        detach(token)


def main() -> None:
    rospy.init_node(NODE_ID, anonymous=False)

    otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "")
    otel_py.setup_tracer(NODE_ID, otlp_endpoint or None)

    meter = metrics.get_meter(NODE_ID)
    global _decisions_counter
    _decisions_counter = meter.create_counter(
        attr.CHARGE_DECISIONS_METRIC,
        description="Charging decisions made by charge_control",
    )

    rospy.Subscriber(INPUT_TOPIC, MonitoredStatus, _callback, queue_size=10)
    rospy.Timer(
        rospy.Duration(5.0),
        lambda _event: otel_py.record_node_heartbeat(NODE_ID),
    )
    _loginfo(f"[{NODE_ID}] ready — subscribed to {INPUT_TOPIC}")
    rospy.on_shutdown(otel_py.force_flush)
    rospy.spin()


if __name__ == "__main__":
    main()
