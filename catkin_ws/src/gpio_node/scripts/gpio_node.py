#!/usr/bin/env python3
"""gpio_node — ROOT span entry point.

Subscribes to /status/base_status (raw bag topic, no trace context),
opens the ROOT OTel span, then republishes each message on
/monitored/base_status with TraceMetadata injected.
"""
import os
import time

import rospy
from opentelemetry import metrics, trace
from opentelemetry.context import attach, detach

from exr_msgs.msg import MobileBaseStatus
from ros1_otel_pipeline_msgs.msg import MonitoredStatus
from ros_opentelemetry_interfaces.msg import KeyValue, TraceMetadata

import ros_opentelemetry_py as otel_py
from ros_opentelemetry_py import attributes as attr

NODE_ID = "gpio_node"
INPUT_TOPIC = "/status/base_status"
OUTPUT_TOPIC = "/monitored/base_status"

_pub = None
_meter = None
_loginfo = otel_py.wrap_logger(rospy.loginfo)
_battery_voltage_gauge_value: float = 0.0
_battery_charge_gauge_value: float = 0.0
_charge_current_gauge_value: float = 0.0
_pcb_temperature_gauge_value: float = 0.0


def _inject_to_ros_msg() -> TraceMetadata:
    """Convert the Python TraceMetadata dataclass to a ROS TraceMetadata message."""
    py_tm = otel_py.inject_trace_context()
    ros_tm = TraceMetadata()
    ros_tm.context = [KeyValue(key=kv.key, value=kv.value) for kv in py_tm.context]
    return ros_tm


def _callback(msg: MobileBaseStatus) -> None:
    tracer = otel_py.get_tracer(NODE_ID)
    with tracer.start_as_current_span(
        "gpio_node::publish_base_status",
        kind=trace.SpanKind.PRODUCER,
    ) as span:
        span.set_attribute(attr.ROS_NODE_NAME, NODE_ID)
        span.set_attribute(attr.ROS_TOPIC_NAME, INPUT_TOPIC)
        span.set_attribute(attr.ROBOT_DOCK_DOCKED, msg.docked)
        span.set_attribute(attr.ROBOT_CHARGER_CHARGING, msg.charging)
        span.set_attribute(attr.ROBOT_CHARGER_FAULT, msg.charger_fault)
        span.set_attribute(attr.ROBOT_SAFETY_ESTOP, msg.emergency_switch_pressed)
        span.set_attribute(attr.ROBOT_MOTOR_RELAY_ENABLED, msg.motor_relay_enabled)
        span.set_attribute(attr.ROBOT_MOTION_STATE, int(msg.motion_state))

        global _battery_voltage_gauge_value, _battery_charge_gauge_value
        global _charge_current_gauge_value, _pcb_temperature_gauge_value
        _battery_voltage_gauge_value = msg.battery_voltage
        _battery_charge_gauge_value = msg.battery_charge_percentage
        _charge_current_gauge_value = msg.charge_current
        _pcb_temperature_gauge_value = msg.pcb_temperature

        out = MonitoredStatus()
        out.payload = msg
        out.trace_metadata = _inject_to_ros_msg()
        out.node_id = NODE_ID
        out.received_at = time.time()

        _pub.publish(out)
        _loginfo(
            "[%s] published seq=%s charge=%.1f%% voltage=%.2fV",
            NODE_ID,
            msg.header.seq,
            msg.battery_charge_percentage,
            msg.battery_voltage,
        )
        otel_py.record_node_heartbeat(NODE_ID)


def main() -> None:
    rospy.init_node(NODE_ID, anonymous=False)

    otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "")
    otel_py.setup_tracer(NODE_ID, otlp_endpoint or None)

    meter = metrics.get_meter(NODE_ID)
    meter.create_observable_gauge(
        attr.BATTERY_VOLTAGE_METRIC,
        callbacks=[lambda _: [metrics.Observation(_battery_voltage_gauge_value)]],
        unit="V",
    )
    meter.create_observable_gauge(
        attr.BATTERY_CHARGE_METRIC,
        callbacks=[lambda _: [metrics.Observation(_battery_charge_gauge_value)]],
        unit="%",
    )
    meter.create_observable_gauge(
        attr.CHARGER_CURRENT_METRIC,
        callbacks=[lambda _: [metrics.Observation(_charge_current_gauge_value)]],
        unit="A",
    )
    meter.create_observable_gauge(
        attr.PCB_TEMPERATURE_METRIC,
        callbacks=[lambda _: [metrics.Observation(_pcb_temperature_gauge_value)]],
        unit="Cel",
    )

    global _pub
    _pub = rospy.Publisher(OUTPUT_TOPIC, MonitoredStatus, queue_size=10)
    rospy.Subscriber(INPUT_TOPIC, MobileBaseStatus, _callback, queue_size=10)
    rospy.Timer(
        rospy.Duration(5.0),
        lambda _event: otel_py.record_node_heartbeat(NODE_ID),
    )

    _loginfo(f"[{NODE_ID}] ready — {INPUT_TOPIC} → {OUTPUT_TOPIC}")
    rospy.on_shutdown(otel_py.force_flush)
    rospy.spin()


if __name__ == "__main__":
    main()
