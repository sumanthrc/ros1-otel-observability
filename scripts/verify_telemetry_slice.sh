#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CATKIN_WS="${CATKIN_WS:-${ROOT_DIR}/catkin_ws}"
RUN_ID="${RUN_ID:-ros1-otel-$(date +%s)}"

JAEGER_URL="${JAEGER_URL:-http://jaeger:16686}"
PROMETHEUS_URL="${PROMETHEUS_URL:-http://prometheus:9090}"
LOKI_URL="${LOKI_URL:-http://loki:3100}"
GRAFANA_URL="${GRAFANA_URL:-http://grafana:3000}"

export ROS_LOG_DIR="${ROS_LOG_DIR:-${ROOT_DIR}/.ros/log}"
export ROS_MASTER_URI="${ROS_MASTER_URI:-http://localhost:11311}"
mkdir -p "${ROS_LOG_DIR}"

PIDS=()

cleanup() {
  for pid in "${PIDS[@]:-}"; do
    if kill -0 "${pid}" >/dev/null 2>&1; then
      kill -- "-${pid}" >/dev/null 2>&1 || true
      kill "${pid}" >/dev/null 2>&1 || true
    fi
  done
}
trap cleanup EXIT

fail() {
  echo "verify_telemetry_slice: $*" >&2
  exit 1
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || fail "missing required command: $1"
}

wait_until() {
  local label="$1"
  local timeout_seconds="$2"
  shift 2
  local start
  start="$(date +%s)"
  until "$@"; do
    if [ "$(($(date +%s) - start))" -ge "${timeout_seconds}" ]; then
      fail "timed out waiting for ${label}"
    fi
    sleep 1
  done
}

ros_master_ready() {
  rosservice list 2>/dev/null | grep -qx '/rosout/get_loggers'
}

service_available() {
  local service_name="$1"
  rosservice list 2>/dev/null | grep -qx "${service_name}"
}

topic_available() {
  local topic_name="$1"
  rostopic list 2>/dev/null | grep -qx "${topic_name}"
}

grafana_ready() {
  curl -fsS "${GRAFANA_URL}/api/health" \
    | jq -e '.database == "ok"' >/dev/null
}

prometheus_ready() {
  curl -fsS "${PROMETHEUS_URL}/-/ready" >/dev/null
}

loki_ready() {
  curl -fsS "${LOKI_URL}/ready" >/dev/null
}

jaeger_ready() {
  curl -fsS "${JAEGER_URL}/api/services" \
    | jq -e '.data | type == "array"' >/dev/null
}

source_ros_setup() {
  [ -f /opt/ros/noetic/setup.bash ] \
    || fail "missing ROS Noetic setup file: /opt/ros/noetic/setup.bash"
  set +u
  source /opt/ros/noetic/setup.bash
  set -u
}

source_catkin_setup() {
  [ -f "${CATKIN_WS}/devel/setup.bash" ] \
    || fail "missing catkin setup file: ${CATKIN_WS}/devel/setup.bash"
  set +u
  source "${CATKIN_WS}/devel/setup.bash"
  set -u
}

source_ros_setup

require_cmd curl
require_cmd jq
require_cmd roscore
require_cmd rosrun
require_cmd rosservice
require_cmd rostopic
require_cmd setsid

pkill -f '/opt/ros/noetic/bin/rosmaster --core -p 11311' >/dev/null 2>&1 || true
pkill -x service_server >/dev/null 2>&1 || true
pkill -x topic_subscriber >/dev/null 2>&1 || true
pkill -x action_server >/dev/null 2>&1 || true

if command -v catkin >/dev/null 2>&1; then
  (cd "${CATKIN_WS}" && catkin build)
else
  (cd "${CATKIN_WS}" && catkin_make)
fi

source_catkin_setup

setsid roscore >"${ROOT_DIR}/.ros/roscore.log" 2>&1 &
PIDS+=("$!")
wait_until "roscore" 30 ros_master_ready

setsid rosrun ros_opentelemetry_examples service_server >"${ROOT_DIR}/.ros/service_server.log" 2>&1 &
PIDS+=("$!")
wait_until "telemetry_echo service" 30 service_available "/telemetry_echo"

rosrun ros_opentelemetry_examples service_client.py "${RUN_ID}" \
  >"${ROOT_DIR}/.ros/service_client.log" 2>&1

setsid rosrun ros_opentelemetry_examples topic_subscriber >"${ROOT_DIR}/.ros/topic_subscriber.log" 2>&1 &
PIDS+=("$!")
wait_until "telemetry_topic" 30 topic_available "/telemetry_topic"

rosrun ros_opentelemetry_examples topic_publisher.py "${RUN_ID}" \
  >"${ROOT_DIR}/.ros/topic_publisher.log" 2>&1

setsid rosrun ros_opentelemetry_examples action_server >"${ROOT_DIR}/.ros/action_server.log" 2>&1 &
PIDS+=("$!")
wait_until "telemetry_action action server" 30 topic_available "/telemetry_action/status"

rosrun ros_opentelemetry_examples action_client.py "${RUN_ID}" \
  >"${ROOT_DIR}/.ros/action_client.log" 2>&1

sleep 5

wait_until "Grafana at ${GRAFANA_URL}" 60 grafana_ready
wait_until "Prometheus at ${PROMETHEUS_URL}" 60 prometheus_ready
wait_until "Loki at ${LOKI_URL}" 120 loki_ready
wait_until "Jaeger at ${JAEGER_URL}" 60 jaeger_ready

curl -fsSG \
  --data-urlencode 'query=ros1_otel_ros_service_requests_total{service="/telemetry_echo"}' \
  "${PROMETHEUS_URL}/api/v1/query" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing ros_service_requests_total metric for /telemetry_echo"

curl -fsSG \
  --data-urlencode 'query=ros1_otel_ros_service_latency_seconds{service="/telemetry_echo"}' \
  "${PROMETHEUS_URL}/api/v1/query" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing ros_service_latency_seconds metric for /telemetry_echo"

curl -fsSG \
  --data-urlencode 'query=ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_service_client"}' \
  "${PROMETHEUS_URL}/api/v1/query" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing ros_node_heartbeat_unixtime metric for ros1_otel_service_client"

curl -fsSG \
  --data-urlencode 'query=ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_service_server"}' \
  "${PROMETHEUS_URL}/api/v1/query" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing ros_node_heartbeat_unixtime metric for ros1_otel_service_server"

curl -fsSG \
  --data-urlencode 'query=ros1_otel_ros_topic_messages_total{topic="/telemetry_topic"}' \
  "${PROMETHEUS_URL}/api/v1/query" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing ros_topic_messages_total metric for /telemetry_topic"

curl -fsSG \
  --data-urlencode 'query=ros1_otel_ros_topic_latency_seconds{topic="/telemetry_topic"}' \
  "${PROMETHEUS_URL}/api/v1/query" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing ros_topic_latency_seconds metric for /telemetry_topic"

curl -fsSG \
  --data-urlencode 'query=ros1_otel_ros_action_goals_total{action="/telemetry_action"}' \
  "${PROMETHEUS_URL}/api/v1/query" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing ros_action_goals_total metric for /telemetry_action"

curl -fsSG \
  --data-urlencode 'query=ros1_otel_ros_action_latency_seconds{action="/telemetry_action"}' \
  "${PROMETHEUS_URL}/api/v1/query" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing ros_action_latency_seconds metric for /telemetry_action"

curl -fsSG \
  --data-urlencode 'query=ros1_otel_ros_action_status{action="/telemetry_action",status="succeeded"}' \
  "${PROMETHEUS_URL}/api/v1/query" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing ros_action_status metric for /telemetry_action"

curl -fsSG \
  --data-urlencode "query={service_namespace=\"ros1-otel\"} |= \"${RUN_ID}\"" \
  "${LOKI_URL}/loki/api/v1/query_range" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing Loki log entry for run_id=${RUN_ID}"

curl -fsSG \
  --data-urlencode "query={service_namespace=\"ros1-otel\"} |= \"${RUN_ID}\" |= \"Telemetry action\"" \
  "${LOKI_URL}/loki/api/v1/query_range" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing Loki action log entry for run_id=${RUN_ID}"

curl -fsSG \
  --data-urlencode "service=ros1_otel_service_client" \
  --data-urlencode "lookback=1h" \
  --data-urlencode "limit=20" \
  "${JAEGER_URL}/api/traces" \
  | jq -e --arg run_id "${RUN_ID}" '
      .data[]
      | select(any(.spans[]?.tags[]?; .key == "run_id" and .value == $run_id))
      | select((.spans | length) >= 2)
    ' >/dev/null \
  || fail "missing Jaeger parent/child trace for run_id=${RUN_ID}"

curl -fsSG \
  --data-urlencode "service=ros1_otel_topic_publisher" \
  --data-urlencode "lookback=1h" \
  --data-urlencode "limit=20" \
  "${JAEGER_URL}/api/traces" \
  | jq -e --arg run_id "${RUN_ID}" '
      .data[]
      | select(any(.spans[]?.tags[]?; .key == "run_id" and .value == $run_id))
      | select((.spans | length) >= 2)
    ' >/dev/null \
  || fail "missing Jaeger topic parent/child trace for run_id=${RUN_ID}"

curl -fsSG \
  --data-urlencode "service=ros1_otel_action_client" \
  --data-urlencode "lookback=1h" \
  --data-urlencode "limit=20" \
  "${JAEGER_URL}/api/traces" \
  | jq -e --arg run_id "${RUN_ID}" '
      .data[]
      | select(any(.spans[]?.tags[]?; .key == "run_id" and .value == $run_id))
      | select((.spans | length) >= 3)
    ' >/dev/null \
  || fail "missing Jaeger action parent/child trace for run_id=${RUN_ID}"

echo "Telemetry Slice verified for run_id=${RUN_ID}"
