# syntax=docker/dockerfile:1

# Shareable image for the ROS 1 gpio_node OpenTelemetry workspace.
#
# Build:
#   docker build -t ros1-otel-workspace:latest .
#
# Run with the observability stack already running on ros1-otel-net:
#   docker run --rm -it --network ros1-otel-net ros1-otel-workspace:latest
#
# The image contains the workspace source and a prebuilt catkin devel space.
# Jaeger, Prometheus, Grafana, Elasticsearch, Kibana, and the Collector are
# intentionally kept outside this image and are started from
# docker-compose.observability.yml.

# Stage 1: C++ telemetry dependency builder
FROM ros:noetic-ros-base-focal AS telemetry-deps

ARG GRPC_VERSION=1.54.3
ARG OTEL_CPP_VERSION=1.21.0
ENV DEBIAN_FRONTEND=noninteractive
SHELL ["/bin/bash", "-lc"]

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    ca-certificates \
    cmake \
    git \
    libssl-dev \
    ninja-build \
    pkg-config \
    zlib1g-dev \
  && rm -rf /var/lib/apt/lists/*

RUN git clone --depth 1 --branch "v${GRPC_VERSION}" \
      https://github.com/grpc/grpc.git /tmp/grpc \
  && git -C /tmp/grpc submodule update --init --depth 1 -- \
      third_party/abseil-cpp \
      third_party/cares/cares \
      third_party/re2 \
      third_party/protobuf \
  && cmake -S /tmp/grpc -B /tmp/grpc/build \
       -DCMAKE_BUILD_TYPE=Release \
       -DBUILD_SHARED_LIBS=ON \
       -DgRPC_INSTALL=ON \
       -DgRPC_BUILD_TESTS=OFF \
       -DgRPC_ABSL_PROVIDER=module \
       -DgRPC_CARES_PROVIDER=module \
       -DgRPC_RE2_PROVIDER=module \
       -DgRPC_SSL_PROVIDER=package \
       -DgRPC_ZLIB_PROVIDER=package \
       -DgRPC_PROTOBUF_PROVIDER=module \
       -DCMAKE_INSTALL_PREFIX=/opt/grpc \
  && cmake --build /tmp/grpc/build --parallel "$(nproc)" \
  && cmake --install /tmp/grpc/build \
  && echo "/opt/grpc/lib" > /etc/ld.so.conf.d/grpc.conf \
  && ldconfig \
  && rm -rf /tmp/grpc

RUN git clone --depth 1 --branch "v${OTEL_CPP_VERSION}" \
      https://github.com/open-telemetry/opentelemetry-cpp.git /tmp/otel-cpp \
  && cmake -S /tmp/otel-cpp -B /tmp/otel-cpp/build \
       -DCMAKE_PREFIX_PATH=/opt/grpc \
       -DCMAKE_BUILD_TYPE=Release \
       -DBUILD_SHARED_LIBS=ON \
       -DWITH_OTLP_GRPC=ON \
       -DWITH_OTLP_HTTP=OFF \
       -DBUILD_TESTING=OFF \
       -DWITH_EXAMPLES=OFF \
       -DWITH_BENCHMARK=OFF \
       -DWITH_FUNC_TESTS=OFF \
       -DCMAKE_INSTALL_PREFIX=/opt/otel-install \
  && cmake --build /tmp/otel-cpp/build --parallel "$(nproc)" \
  && cmake --install /tmp/otel-cpp/build \
  && rm -rf /tmp/otel-cpp


# Stage 2: workspace runtime image
FROM ros:noetic-ros-base-focal

ENV DEBIAN_FRONTEND=noninteractive \
    ROS_DISTRO=noetic \
    ROS_MASTER_URI=http://localhost:11311 \
    ROS_LOG_DIR=/workspace/ros1-otel/.ros/log \
    CATKIN_WS=/workspace/ros1-otel/catkin_ws

SHELL ["/bin/bash", "-lc"]

RUN apt-get update && apt-get install -y --no-install-recommends \
    bash-completion \
    build-essential \
    ca-certificates \
    cmake \
    curl \
    jq \
    libssl1.1 \
    netcat-openbsd \
    ninja-build \
    pkg-config \
    procps \
    python3-catkin-tools \
    python3-pip \
    python3-rosdep \
    python3-rosinstall \
    python3-vcstool \
    ripgrep \
    zlib1g \
    ros-noetic-message-generation \
    ros-noetic-message-runtime \
    ros-noetic-roscpp \
    ros-noetic-roslaunch \
    ros-noetic-rosunit \
    ros-noetic-rospy \
    ros-noetic-rostest \
    ros-noetic-std-msgs \
  && rm -rf /var/lib/apt/lists/*

RUN python3 -m pip install --no-cache-dir --upgrade pip setuptools wheel \
  && python3 -m pip install --no-cache-dir --ignore-installed PyYAML \
  && python3 -m pip install --no-cache-dir \
    opentelemetry-api \
    opentelemetry-sdk \
    opentelemetry-exporter-otlp-proto-grpc \
    opentelemetry-exporter-otlp-proto-http \
    grpcio-tools

COPY --from=telemetry-deps /opt/grpc /usr/local
COPY --from=telemetry-deps /opt/otel-install /usr/local
RUN ldconfig && rosdep init 2>/dev/null || true

COPY docker/entrypoint.sh /ros1-otel-entrypoint.sh
RUN chmod +x /ros1-otel-entrypoint.sh

WORKDIR /workspace/ros1-otel
COPY . /workspace/ros1-otel

RUN mkdir -p "${ROS_LOG_DIR}" \
  && source /opt/ros/noetic/setup.bash \
  && python3 -m grpc_tools.protoc \
       -I "${CATKIN_WS}/src/grpc_client/proto" \
       --python_out="${CATKIN_WS}/src/grpc_client/scripts" \
       --grpc_python_out="${CATKIN_WS}/src/grpc_client/scripts" \
       "${CATKIN_WS}/src/grpc_client/proto/telemetry.proto" \
  && cd "${CATKIN_WS}" \
  && catkin build

ENTRYPOINT ["/ros1-otel-entrypoint.sh"]
CMD ["bash", "-lc", "source /opt/ros/noetic/setup.bash && source catkin_ws/devel/setup.bash && roslaunch gpio_node pipeline.launch"]
