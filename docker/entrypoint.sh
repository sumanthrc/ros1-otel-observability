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

# Generate gRPC stubs from proto if they haven't been generated yet.
_PROTO="${CATKIN_WS}/src/grpc_client/proto/telemetry.proto"
_SCRIPTS="${CATKIN_WS}/src/grpc_client/scripts"
if [ -f "${_PROTO}" ] && [ ! -f "${_SCRIPTS}/telemetry_pb2.py" ]; then
  echo "[entrypoint] Generating gRPC stubs from ${_PROTO}..."
  python3 -m grpc_tools.protoc \
    -I "${CATKIN_WS}/src/grpc_client/proto" \
    --python_out="${_SCRIPTS}" \
    --grpc_python_out="${_SCRIPTS}" \
    "${_PROTO}"
fi

exec "$@"
