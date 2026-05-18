FROM ros:noetic-ros-base-focal

ARG AGENT_UID=1000
ARG AGENT_GID=1000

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
    git \
    jq \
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
  && python3 -m pip install --no-cache-dir \
    opentelemetry-api \
    opentelemetry-sdk \
    opentelemetry-exporter-otlp-proto-grpc \
    opentelemetry-exporter-otlp-proto-http \
    pytest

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
