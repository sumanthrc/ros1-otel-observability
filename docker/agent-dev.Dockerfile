# ── Stage 1: builder ──────────────────────────────────────────────────────────
# Builds gRPC 1.54.x from source (bringing its own protobuf 3.21.x, abseil,
# c-ares, and re2 as submodule deps), then compiles opentelemetry-cpp 1.21.0
# against those.  Only the two install prefixes land in the final image;
# source trees, object files, and cmake caches are discarded.
FROM ros:noetic-ros-base-focal AS builder

ARG GRPC_VERSION=1.54.3
ARG OTEL_CPP_VERSION=1.21.0
ENV DEBIAN_FRONTEND=noninteractive

# Build tools + system deps used by gRPC cmake.
# We satisfy OpenSSL and zlib from apt to avoid building boringssl (~15 min).
# abseil, c-ares, re2, and protobuf come from gRPC's own pinned submodules
# because Ubuntu Focal's apt copies are too old to meet gRPC 1.54's requirements.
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

# ── gRPC 1.54.x (+ protobuf 3.21.x + abseil + c-ares + re2) ─────────────────
# Clone only the four submodules actually required for our provider choices;
# skip boringssl, benchmark, googletest, and zlib.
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
  && rm -rf /tmp/grpc \
  && echo "/opt/grpc/lib" > /etc/ld.so.conf.d/grpc.conf \
  && ldconfig

# ── opentelemetry-cpp 1.21.0 ─────────────────────────────────────────────────
# CMAKE_PREFIX_PATH points cmake at the source-built gRPC so that:
#   • find_package(gRPC CONFIG REQUIRED)   → /opt/grpc/lib/cmake/grpc/gRPCConfig.cmake
#   • find_package(Protobuf REQUIRED)      → /opt/grpc/lib/cmake/protobuf/
#   • Protobuf_PROTOC_EXECUTABLE           → /opt/grpc/bin/protoc  (3.21.x)
# protoc 3.21 recognises --experimental_allow_proto3_optional, so the
# opentelemetry-proto compilation succeeds.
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


# ── Stage 2: runtime ──────────────────────────────────────────────────────────
# Clean ROS Noetic base.  gRPC, protobuf, abseil, and opentelemetry-cpp all
# come from the builder stage copies below; nothing from apt for those.
FROM ros:noetic-ros-base-focal

ARG AGENT_UID=1000
ARG AGENT_GID=1000

ENV DEBIAN_FRONTEND=noninteractive \
    ROS_DISTRO=noetic \
    ROS_MASTER_URI=http://localhost:11311 \
    ROS_LOG_DIR=/workspace/ros1-otel/.ros/log \
    CATKIN_WS=/workspace/ros1-otel/catkin_ws

SHELL ["/bin/bash", "-lc"]

# Runtime + catkin-build dependencies.
# apt gRPC/protobuf packages are intentionally absent: the source-built
# versions copied below replace them entirely and avoid the two-protobuf-
# version symbol-conflict that would occur if both were present.
# libssl1.1 and zlib1g are the only gRPC runtime deps still coming from apt
# (the builder used system OpenSSL and zlib rather than boringssl/bundled-zlib).
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash-completion \
    build-essential \
    ca-certificates \
    cmake \
    curl \
    git \
    jq \
    libssl1.1 \
    lsb-release \
    netcat-openbsd \
    ninja-build \
    pkg-config \
    procps \
    python3-catkin-tools \
    python3-pip \
    python3-rosdep \
    python3-rosinstall \
    python3-venv \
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

RUN apt-get update && apt-get install -y --no-install-recommends \
    gnupg \
  && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
  && apt-get install -y --no-install-recommends nodejs \
  && npm install -g @openai/codex \
  && rm -rf /var/lib/apt/lists/*

RUN python3 -m pip install --no-cache-dir --upgrade pip setuptools wheel \
  && python3 -m pip install --no-cache-dir --ignore-installed PyYAML \
  && python3 -m pip install --no-cache-dir \
    opentelemetry-api \
    opentelemetry-sdk \
    opentelemetry-exporter-otlp-proto-grpc \
    opentelemetry-exporter-otlp-proto-http \
    pytest \
    grpcio-tools \
    conan==2.12.2

# Copy source-built gRPC (+ protobuf 3.21.x + abseil + c-ares + re2) into the
# standard system prefix so cmake's default search paths and the dynamic linker
# find everything without extra flags.
# This also installs the real gRPCConfig.cmake — no hand-written wrapper needed.
COPY --from=builder /opt/grpc         /usr/local

# Copy opentelemetry-cpp headers, shared libs, and cmake config.
COPY --from=builder /opt/otel-install /usr/local

RUN ldconfig

RUN rosdep init 2>/dev/null || true

RUN groupadd --gid "${AGENT_GID}" agent \
  && useradd --uid "${AGENT_UID}" --gid "${AGENT_GID}" --create-home --shell /bin/bash agent \
  && mkdir -p /workspace \
  && chown -R agent:agent /workspace /home/agent

COPY docker/entrypoint.sh /ros1-otel-entrypoint.sh
RUN chmod +x /ros1-otel-entrypoint.sh

WORKDIR /workspace/ros1-otel

USER agent

ENTRYPOINT ["/ros1-otel-entrypoint.sh"]
CMD ["bash"]
