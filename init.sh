#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  cat <<'EOF'
Usage:
  ./init.sh --check   Fast workspace health check
  ./init.sh           Run the rosbag replay telemetry verification loop
EOF
}

check_workspace() {
  test -d "${ROOT_DIR}/.harness"
  test -d "${ROOT_DIR}/catkin_ws/src"
  test -d "${ROOT_DIR}/tests"
  test -x "${ROOT_DIR}/scripts/verify_bag_topic_replay.sh"

  if [ -f /opt/ros/noetic/setup.bash ]; then
    set +u
    source /opt/ros/noetic/setup.bash
    set -u
    command -v catkin >/dev/null 2>&1 || command -v catkin_make >/dev/null 2>&1
  fi

  echo "init.sh --check: workspace structure OK"
}

case "${1:-}" in
  --check)
    check_workspace
    ;;
  -h|--help)
    usage
    ;;
  "")
    exec "${ROOT_DIR}/scripts/verify_bag_topic_replay.sh"
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac
