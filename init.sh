#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  cat <<'EOF'
Usage:
  ./init.sh --check   Fast workspace health check
  ./init.sh           Run the live gpio_node pipeline developer check
EOF
}

check_workspace() {
  test -d "${ROOT_DIR}/.harness"
  test -d "${ROOT_DIR}/catkin_ws/src"
  test -x "${ROOT_DIR}/scripts/check_agent_sandbox.sh"
  test -x "${ROOT_DIR}/scripts/dev_check.sh"
  test -f "${ROOT_DIR}/catkin_ws/src/gpio_node/scripts/gpio_node.py"
  test -f "${ROOT_DIR}/catkin_ws/src/gpio_node/launch/pipeline.launch"
  test -f "${ROOT_DIR}/catkin_ws/src/exr_msgs/msg/MobileBaseStatus.msg"
  test -f "${ROOT_DIR}/catkin_ws/src/ros1_otel_pipeline_msgs/msg/MonitoredStatus.msg"
  test -f "${ROOT_DIR}/catkin_ws/src/ros_opentelemetry_interfaces/msg/TraceMetadata.msg"
  test -f "${ROOT_DIR}/observability/otel-collector.yaml"
  test -f "${ROOT_DIR}/observability/prometheus.yml"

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
    exec "${ROOT_DIR}/scripts/dev_check.sh"
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac
