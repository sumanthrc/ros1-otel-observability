#!/usr/bin/env bash
set -euo pipefail

export ROS_MASTER_URI="${ROS_MASTER_URI:-http://localhost:11311}"

set +u
source /opt/ros/noetic/setup.bash

if [ -f "${CATKIN_WS:-/workspace/ros1-otel/catkin_ws}/devel/setup.bash" ]; then
  source "${CATKIN_WS:-/workspace/ros1-otel/catkin_ws}/devel/setup.bash"
fi
set -u

mkdir -p "${ROS_LOG_DIR:-/workspace/ros1-otel/.ros/log}"
mkdir -p "${HOME:-/root}"
mkdir -p "${CODEX_HOME:-${HOME:-/root}/.codex}"

exec "$@"
