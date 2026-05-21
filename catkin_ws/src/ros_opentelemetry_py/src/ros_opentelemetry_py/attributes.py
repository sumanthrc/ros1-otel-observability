"""Telemetry schema constants for the live ROS 1 pipeline."""

ROS_TOPIC_NAME = "ros.topic.name"
ROS_NODE_NAME = "ros.node.name"

ROBOT_BATTERY_VOLTAGE = "robot.battery.voltage"
ROBOT_BATTERY_CHARGE = "robot.battery.charge"
ROBOT_CHARGER_CURRENT = "robot.charger.current"
ROBOT_CHARGER_CHARGING = "robot.charger.charging"
ROBOT_CHARGER_FAULT = "robot.charger.fault"
ROBOT_DOCK_DOCKED = "robot.dock.docked"
ROBOT_SAFETY_ESTOP = "robot.safety.emergency_switch_pressed"
ROBOT_MOTOR_RELAY_ENABLED = "robot.motor.relay_enabled"
ROBOT_MOTION_STATE = "robot.motion.state"
ROBOT_PCB_TEMPERATURE = "robot.pcb.temperature"
ROBOT_CHARGER_DECISION = "robot.charger.decision"

BASE_STATUS_SPAN_ATTRIBUTES = (
    ROS_TOPIC_NAME,
    ROS_NODE_NAME,
    ROBOT_CHARGER_CHARGING,
    ROBOT_CHARGER_FAULT,
    ROBOT_DOCK_DOCKED,
    ROBOT_SAFETY_ESTOP,
    ROBOT_MOTOR_RELAY_ENABLED,
    ROBOT_MOTION_STATE,
)

BATTERY_VOLTAGE_METRIC = "robot.battery.voltage"
BATTERY_CHARGE_METRIC = "robot.battery.charge"
CHARGER_CURRENT_METRIC = "robot.charger.current"
PCB_TEMPERATURE_METRIC = "robot.pcb.temperature"
NODE_HEARTBEAT_METRIC = "ros.node.heartbeat.time"
ROS_SERVICE_REQUESTS_METRIC = "ros.service.request"
ROS_SERVICE_LATENCY_METRIC = "ros.service.request.duration"
CHARGE_DECISIONS_METRIC = "robot.charger.decision"
GRPC_FAILURES_METRIC = "rpc.client.failures"

BASE_STATUS_METRIC_NAMES = (
    BATTERY_VOLTAGE_METRIC,
    BATTERY_CHARGE_METRIC,
    CHARGER_CURRENT_METRIC,
    PCB_TEMPERATURE_METRIC,
)
