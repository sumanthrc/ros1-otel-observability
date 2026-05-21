#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CATKIN_WS="${CATKIN_WS:-${ROOT_DIR}/catkin_ws}"

fail() {
  local step="$1"
  local detail="$2"
  cat >&2 <<EOF
dev_check: ${step} failed.
${detail}

Useful next steps:
- Re-run the failing command directly to see full context.
- Check generated logs under ${ROOT_DIR}/.ros/ and ${CATKIN_WS}/logs/.
- If live pipeline verification failed, confirm the observability stack is running and reachable on the shared Docker network.
EOF
  exit 1
}

run_step() {
  local label="$1"
  shift
  echo "==> ${label}"
  "$@" || fail "${label}" "Command: $*"
}

source_ros_setup() {
  [ -f /opt/ros/noetic/setup.bash ] \
    || fail "ROS setup" "Missing /opt/ros/noetic/setup.bash. Run this inside the ROS Noetic agent container."
  set +u
  source /opt/ros/noetic/setup.bash
  set -u
}

run_step "sandbox checks" "${ROOT_DIR}/scripts/check_agent_sandbox.sh"

run_step "live pipeline source layout" bash -c "
  test -f '${CATKIN_WS}/src/gpio_node/scripts/gpio_node.py' &&
  test -f '${CATKIN_WS}/src/gpio_node/launch/pipeline.launch' &&
  test -f '${CATKIN_WS}/src/exr_msgs/msg/MobileBaseStatus.msg' &&
  test -f '${CATKIN_WS}/src/ros1_otel_pipeline_msgs/msg/MonitoredStatus.msg' &&
  test -f '${CATKIN_WS}/src/ros_opentelemetry_interfaces/msg/TraceMetadata.msg' &&
  test -f '${CATKIN_WS}/src/ros_opentelemetry_py/src/ros_opentelemetry_py/__init__.py' &&
  test -f '${ROOT_DIR}/observability/otel-collector.yaml' &&
  test -f '${ROOT_DIR}/observability/prometheus.yml' &&
  test -f '${ROOT_DIR}/observability/grafana/provisioning/datasources/datasources.yml'
"

echo "==> catkin live pipeline build/tests"
source_ros_setup
if command -v catkin >/dev/null 2>&1; then
  (
    cd "${CATKIN_WS}"
    catkin build --catkin-make-args run_tests
  ) || fail "catkin live pipeline build/tests" "Command: cd ${CATKIN_WS} && catkin build --catkin-make-args run_tests"
else
  (
    cd "${CATKIN_WS}"
    catkin_make run_tests
  ) || fail "catkin live pipeline build/tests" "Command: cd ${CATKIN_WS} && catkin_make run_tests"
fi

if [ -f "${CATKIN_WS}/devel/setup.bash" ]; then
  set +u
  source "${CATKIN_WS}/devel/setup.bash"
  set -u
else
  fail "catkin workspace setup" "Missing ${CATKIN_WS}/devel/setup.bash after build."
fi

run_step "catkin test result summary" catkin_test_results "${CATKIN_WS}/build"

run_step "pipeline launch XML" roslaunch --files gpio_node pipeline.launch

echo "dev_check: all checks passed for live gpio_node pipeline"
