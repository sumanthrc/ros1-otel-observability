#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CATKIN_WS="${CATKIN_WS:-${ROOT_DIR}/catkin_ws}"
BAG_PATH="${BAG_PATH:-${ROOT_DIR}/exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag}"
BAG_TOPIC="${BAG_TOPIC:-/status/base_status}"
INSTRUMENTED_TOPIC="${INSTRUMENTED_TOPIC:-/telemetry_bag/status/base_status}"
REPLAY_LIMIT="${REPLAY_LIMIT:-10}"

JAEGER_URL="${JAEGER_URL:-http://jaeger:16686}"
PROMETHEUS_URL="${PROMETHEUS_URL:-http://prometheus:9090}"
LOKI_URL="${LOKI_URL:-http://loki:3100}"
GRAFANA_URL="${GRAFANA_URL:-http://grafana:3000}"

export ROS_LOG_DIR="${ROS_LOG_DIR:-${ROOT_DIR}/.ros/log}"
export ROS_MASTER_URI="${ROS_MASTER_URI:-http://localhost:11311}"
export ROS1_OTEL_ROOT="${ROOT_DIR}"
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
  echo "verify_bag_topic_replay: $*" >&2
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

topic_available() {
  local topic_name="$1"
  rostopic list 2>/dev/null | grep -qx "${topic_name}"
}

grafana_ready() {
  curl -fsS "${GRAFANA_URL}/api/health" | jq -e '.database == "ok"' >/dev/null
}

grafana_replay_dashboard_has_datasource_queries() {
  curl -fsS "${GRAFANA_URL}/api/dashboards/uid/ros1-rosbag-replay" \
    | jq -e '
        .dashboard as $dashboard
        | ($dashboard.uid == "ros1-rosbag-replay")
        and ([
          $dashboard.panels[]?
          | select(.datasource.uid == "Prometheus")
          | .targets[]?.expr? // ""
          | select(test("ros1_otel_rosbag_replay_(messages_total|failures_total|duration_seconds|processing_latency_seconds)"))
        ] | length >= 4)
        and ([
          $dashboard.panels[]?
          | select(.datasource.uid == "Loki")
          | .targets[]?.expr? // ""
          | select(contains("service_namespace=\"ros1-otel\"") and contains("trace_id"))
        ] | length >= 1)
        and ([
          $dashboard.panels[]?
          | select(.datasource.uid == "Jaeger")
          | .targets[]?
          | select((.queryType? == "traceId") and ((.traceId? // "") | contains("$replay_trace_id")))
        ] | length >= 1)
      ' >/dev/null
}

prometheus_ready() {
  curl -fsS "${PROMETHEUS_URL}/-/ready" >/dev/null
}

loki_ready() {
  curl -fsS "${LOKI_URL}/ready" >/dev/null
}

jaeger_ready() {
  curl -fsS "${JAEGER_URL}/api/services" | jq -e '.data | type == "array"' >/dev/null
}

prometheus_count() {
  curl -fsSG \
    --data-urlencode "query=ros1_otel_rosbag_replay_messages_total{bag_path=\"${BAG_PATH}\",original_topic=\"${BAG_TOPIC}\",instrumented_topic=\"${INSTRUMENTED_TOPIC}\",status=\"ok\"}" \
    "${PROMETHEUS_URL}/api/v1/query" \
    | jq -r 'if (.data.result | length) == 0 then "__missing__" else ([.data.result[]?.value[1] | tonumber] | add // 0) end'
}

prometheus_failure_count() {
  local topic="$1"
  local instrumented_topic="$2"
  curl -fsSG \
    --data-urlencode "query=ros1_otel_rosbag_replay_failures_total{bag_path=\"${BAG_PATH}\",original_topic=\"${topic}\",instrumented_topic=\"${instrumented_topic}\",failure_type=\"validation\"}" \
    "${PROMETHEUS_URL}/api/v1/query" \
    | jq -r 'if (.data.result | length) == 0 then "__missing__" else ([.data.result[]?.value[1] | tonumber] | add // 0) end'
}

prometheus_duration() {
  curl -fsSG \
    --data-urlencode "query=ros1_otel_rosbag_replay_duration_seconds{bag_path=\"${BAG_PATH}\",original_topic=\"${BAG_TOPIC}\",instrumented_topic=\"${INSTRUMENTED_TOPIC}\"}" \
    "${PROMETHEUS_URL}/api/v1/query" \
    | jq -r 'if (.data.result | length) == 0 then "__missing__" else ([.data.result[]?.value[1] | tonumber] | max // 0) end'
}

prometheus_processing_latency() {
  curl -fsSG \
    --data-urlencode "query=ros1_otel_rosbag_replay_processing_latency_seconds{bag_path=\"${BAG_PATH}\",original_topic=\"${BAG_TOPIC}\",instrumented_topic=\"${INSTRUMENTED_TOPIC}\"}" \
    "${PROMETHEUS_URL}/api/v1/query" \
    | jq -r 'if (.data.result | length) == 0 then "__missing__" else ([.data.result[]?.value[1] | tonumber] | min // -1) end'
}

grafana_prometheus_count() {
  curl -fsSG \
    --data-urlencode "query=ros1_otel_rosbag_replay_messages_total{bag_path=\"${BAG_PATH}\",original_topic=\"${BAG_TOPIC}\",instrumented_topic=\"${INSTRUMENTED_TOPIC}\",status=\"ok\"}" \
    "${GRAFANA_URL}/api/datasources/proxy/uid/Prometheus/api/v1/query" \
    | jq -r '[.data.result[]?.value[1] | tonumber] | add // 0'
}

grafana_loki_has_replay_log() {
  local trace_id="$1"
  local payload_hash="$2"
  curl -fsSG \
    --data-urlencode "query={service_namespace=\"ros1-otel\"} | trace_id=\"${trace_id}\" |= \"${payload_hash}\"" \
    "${GRAFANA_URL}/api/datasources/proxy/uid/Loki/loki/api/v1/query_range" \
    | jq -e '.data.result | length > 0' >/dev/null
}

grafana_jaeger_has_replay_trace() {
  local trace_id="$1"
  local expected_message_count="$2"
  curl -fsS \
    "${GRAFANA_URL}/api/datasources/proxy/uid/Jaeger/api/traces/${trace_id}" \
    | jq -e --arg trace_id "${trace_id}" --argjson message_count "${expected_message_count}" '
        .data[]
        | select(.traceID == $trace_id)
        | select((.spans | length) >= ($message_count + 1))
      ' >/dev/null
}

source_ros_setup() {
  [ -f /opt/ros/noetic/setup.bash ] || fail "missing ROS Noetic setup file"
  set +u
  source /opt/ros/noetic/setup.bash
  set -u
}

source_catkin_setup() {
  [ -f "${CATKIN_WS}/devel/setup.bash" ] || fail "missing catkin setup file"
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

[ -f "${BAG_PATH}" ] || fail "bag file not found: ${BAG_PATH}"

if command -v catkin >/dev/null 2>&1; then
  (cd "${CATKIN_WS}" && catkin build)
else
  (cd "${CATKIN_WS}" && catkin_make)
fi

source_catkin_setup

pkill -f '/opt/ros/noetic/bin/rosmaster --core -p 11311' >/dev/null 2>&1 || true
pkill -x bag_topic_subscriber >/dev/null 2>&1 || true

wait_until "Grafana at ${GRAFANA_URL}" 60 grafana_ready
wait_until "Prometheus at ${PROMETHEUS_URL}" 60 prometheus_ready
wait_until "Loki at ${LOKI_URL}" 120 loki_ready
wait_until "Jaeger at ${JAEGER_URL}" 60 jaeger_ready
wait_until "Grafana Replay Dashboard with Prometheus, Loki, and Jaeger replay queries" 60 grafana_replay_dashboard_has_datasource_queries

before_count="$(prometheus_count)"
before_success_failures="$(prometheus_failure_count "${BAG_TOPIC}" "${INSTRUMENTED_TOPIC}")"
missing_topic="/status/not_base_status"
missing_instrumented_topic="/telemetry_bag/status/not_base_status"
before_missing_failures="$(prometheus_failure_count "${missing_topic}" "${missing_instrumented_topic}")"

setsid roscore >"${ROOT_DIR}/.ros/bag_roscore.log" 2>&1 &
PIDS+=("$!")
wait_until "roscore" 30 ros_master_ready

setsid rosrun ros_opentelemetry_examples bag_topic_subscriber \
  _instrumented_topic:="${INSTRUMENTED_TOPIC}" \
  >"${ROOT_DIR}/.ros/bag_topic_subscriber.log" 2>&1 &
PIDS+=("$!")
wait_until "bag telemetry topic" 30 topic_available "${INSTRUMENTED_TOPIC}"

rosrun ros_opentelemetry_examples bag_topic_replayer.py \
  --bag "${BAG_PATH}" \
  --topic "${BAG_TOPIC}" \
  --limit "${REPLAY_LIMIT}" \
  --manifest "${ROOT_DIR}/.ros/bag-replay-status_base_status-latest.json" \
  >"${ROOT_DIR}/.ros/bag_topic_replayer.log" 2>&1

manifest_output="$(
  jq -r 'select(.event == "replay-manifest-written") | .manifest_path' \
    "${ROOT_DIR}/.ros/bag_topic_replayer.log" \
    | tail -n 1
)"

[ -f "${manifest_output}" ] || fail "manifest was not written: ${manifest_output}"

python3 "${ROOT_DIR}/scripts/check_bag_manifest.py" "${manifest_output}" \
  >"${ROOT_DIR}/.ros/bag_manifest_check.log" 2>&1 \
  || fail "manifest did not match rosbag; see ${ROOT_DIR}/.ros/bag_manifest_check.log"

message_count="$(jq -r '.message_count' "${manifest_output}")"
root_trace_id="$(jq -r '.root_trace_id' "${manifest_output}")"
first_payload_hash="$(jq -r '.messages[0].payload_hash' "${manifest_output}")"
last_payload_hash="$(jq -r '.messages[-1].payload_hash' "${manifest_output}")"

sleep 5

after_count="$(prometheus_count)"
after_success_failures="$(prometheus_failure_count "${BAG_TOPIC}" "${INSTRUMENTED_TOPIC}")"
after_duration="$(prometheus_duration)"
after_processing_latency="$(prometheus_processing_latency)"

if [ "${after_count}" = "__missing__" ]; then
  fail "missing Prometheus replay metric ros1_otel_rosbag_replay_messages_total for bag_path=${BAG_PATH} original_topic=${BAG_TOPIC} instrumented_topic=${INSTRUMENTED_TOPIC}"
fi

if ! python3 - <<PY
observed = float("${after_count}")
expected = int("${message_count}")
raise SystemExit(0 if observed >= expected else 1)
PY
then
  fail "Prometheus rosbag replay message count ${after_count} is less than manifest message_count ${message_count} (before=${before_count})"
fi

if [ "${after_success_failures}" = "__missing__" ]; then
  fail "missing Prometheus replay metric ros1_otel_rosbag_replay_failures_total for bag_path=${BAG_PATH} original_topic=${BAG_TOPIC} instrumented_topic=${INSTRUMENTED_TOPIC}"
fi

if [ "${after_success_failures}" != "${before_success_failures}" ]; then
  fail "Prometheus rosbag replay failure count changed during successful replay: before=${before_success_failures} after=${after_success_failures}"
fi

if [ "${after_duration}" = "__missing__" ]; then
  fail "missing Prometheus replay metric ros1_otel_rosbag_replay_duration_seconds for bag_path=${BAG_PATH} original_topic=${BAG_TOPIC} instrumented_topic=${INSTRUMENTED_TOPIC}"
fi

if ! python3 - <<PY
duration = float("${after_duration}")
raise SystemExit(0 if duration > 0.0 else 1)
PY
then
  fail "Prometheus rosbag replay duration metric was missing or non-positive: duration=${after_duration}"
fi

if [ "${after_processing_latency}" = "__missing__" ]; then
  fail "missing Prometheus replay metric ros1_otel_rosbag_replay_processing_latency_seconds for bag_path=${BAG_PATH} original_topic=${BAG_TOPIC} instrumented_topic=${INSTRUMENTED_TOPIC}"
fi

if ! python3 - <<PY
latency = float("${after_processing_latency}")
raise SystemExit(0 if latency >= 0.0 else 1)
PY
then
  fail "Prometheus rosbag replay processing latency metric was missing or negative: latency=${after_processing_latency}"
fi

if rosrun ros_opentelemetry_examples bag_topic_replayer.py \
  --bag "${BAG_PATH}" \
  --topic "${missing_topic}" \
  --limit "${REPLAY_LIMIT}" \
  --manifest "${ROOT_DIR}/.ros/bag-replay-missing-topic.json" \
  >"${ROOT_DIR}/.ros/bag_topic_replayer_missing_topic.log" 2>&1
then
  fail "invalid topic replay unexpectedly succeeded"
fi

sleep 5
after_missing_failures="$(prometheus_failure_count "${missing_topic}" "${missing_instrumented_topic}")"
if [ "${after_missing_failures}" = "__missing__" ]; then
  fail "missing Prometheus replay metric ros1_otel_rosbag_replay_failures_total for bag_path=${BAG_PATH} original_topic=${missing_topic} instrumented_topic=${missing_instrumented_topic}"
fi

if ! python3 - <<PY
before = float("${before_missing_failures}")
after = float("${after_missing_failures}")
raise SystemExit(0 if after > before else 1)
PY
then
  fail "Prometheus rosbag replay failure count did not increase for invalid topic: before=${before_missing_failures} after=${after_missing_failures}"
fi

curl -fsSG \
  --data-urlencode "query={service_namespace=\"ros1-otel\"} | trace_id=\"${root_trace_id}\" |= \"${first_payload_hash}\"" \
  "${LOKI_URL}/loki/api/v1/query_range" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing Loki trace/span log evidence for first replayed bag message trace ${root_trace_id}"

curl -fsSG \
  --data-urlencode "query={service_namespace=\"ros1-otel\"} | trace_id=\"${root_trace_id}\" |= \"${last_payload_hash}\"" \
  "${LOKI_URL}/loki/api/v1/query_range" \
  | jq -e '.data.result | length > 0' >/dev/null \
  || fail "missing Loki trace/span log evidence for last replayed bag message trace ${root_trace_id}"

curl -fsSG \
  --data-urlencode "service=ros1_otel_bag_replayer" \
  --data-urlencode "lookback=1h" \
  --data-urlencode "limit=20" \
  "${JAEGER_URL}/api/traces" \
  | jq -e --arg trace_id "${root_trace_id}" --argjson message_count "${message_count}" '
      .data[]
      | select(.traceID == $trace_id)
      | select((.spans | length) >= ($message_count + 1))
    ' >/dev/null \
  || fail "missing Jaeger replay trace evidence ${root_trace_id}"

grafana_count="$(grafana_prometheus_count)"
if ! python3 - <<PY
observed = float("${grafana_count}")
expected = int("${message_count}")
raise SystemExit(0 if observed >= expected else 1)
PY
then
  fail "missing Grafana Prometheus datasource replay metric evidence: count=${grafana_count} expected=${message_count}"
fi

grafana_loki_has_replay_log "${root_trace_id}" "${first_payload_hash}" \
  || fail "missing Grafana Loki datasource replay log evidence for trace ${root_trace_id}"

grafana_jaeger_has_replay_trace "${root_trace_id}" "${message_count}" \
  || fail "missing Grafana Jaeger datasource replay trace evidence ${root_trace_id}"

echo "Bag topic replay verified manifest=${manifest_output} root_trace_id=${root_trace_id} message_count=${message_count} prometheus_count=${after_count} replay_duration_seconds=${after_duration} processing_latency_seconds=${after_processing_latency} failure_count=${after_missing_failures} grafana_prometheus_count=${grafana_count}"
