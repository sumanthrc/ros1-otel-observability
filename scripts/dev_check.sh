#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CATKIN_WS="${CATKIN_WS:-${ROOT_DIR}/catkin_ws}"
REPLAY_LIMIT="${REPLAY_LIMIT:-10}"

fail() {
  local step="$1"
  local detail="$2"
  cat >&2 <<EOF
dev_check: ${step} failed.
${detail}

Useful next steps:
- Re-run the failing command directly to see full context.
- Check generated logs under ${ROOT_DIR}/.ros/ and ${CATKIN_WS}/logs/.
- If telemetry verification failed, confirm the observability stack is running and reachable on the shared Docker network.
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

echo "==> catkin focused tests"
source_ros_setup
if command -v catkin >/dev/null 2>&1; then
  (
    cd "${CATKIN_WS}"
    catkin build --catkin-make-args run_tests
  ) || fail "catkin focused tests" "Command: cd ${CATKIN_WS} && catkin build --catkin-make-args run_tests"
else
  (
    cd "${CATKIN_WS}"
    catkin_make run_tests
  ) || fail "catkin focused tests" "Command: cd ${CATKIN_WS} && catkin_make run_tests"
fi

run_step "catkin test result summary" catkin_test_results "${CATKIN_WS}/build"

echo "==> telemetry verification"
echo "REPLAY_LIMIT=${REPLAY_LIMIT}"
REPLAY_LIMIT="${REPLAY_LIMIT}" "${ROOT_DIR}/scripts/verify_bag_topic_replay.sh" \
  || fail "telemetry verification" "Command: REPLAY_LIMIT=${REPLAY_LIMIT} ${ROOT_DIR}/scripts/verify_bag_topic_replay.sh"

echo "dev_check: all checks passed for rosbag replay verification"
