# ros1-otel

Native ROS 1 telemetry workspace for the live `gpio_node` pipeline.

The retained project instruments `/status/base_status` messages, starts the root OpenTelemetry span in `gpio_node`, republishes trace-aware `MonitoredStatus` messages on `/monitored/base_status`, and exports traces, metrics, and logs through the OpenTelemetry Collector.

## Layout

- `catkin_ws/` - ROS Noetic catkin workspace.
- `catkin_ws/src/gpio_node/` - root span producer for base-status telemetry.
- `catkin_ws/src/exr_msgs/` - recreated `MobileBaseStatus` message used by `gpio_node`.
- `catkin_ws/src/ros1_otel_pipeline_msgs/` - `MonitoredStatus` payload plus trace metadata.
- `catkin_ws/src/ros_opentelemetry_interfaces/` - trace context carrier messages.
- `catkin_ws/src/ros_opentelemetry_py/` and `catkin_ws/src/ros_opentelemetry_cpp/` - OpenTelemetry helpers for Python and C++ nodes.
- `catkin_ws/src/charge_control/`, `catkin_ws/src/grpc_client/`, `catkin_ws/src/health_monitor/`, `catkin_ws/src/monitoring_aggregator/` - downstream live-pipeline consumers.
- `observability/` - OpenTelemetry Collector, Prometheus, Elasticsearch/Kibana, and Grafana configuration.
- `scripts/check_agent_sandbox.sh` and `scripts/dev_check.sh` - default workspace checks.
- `.agents/skills/` - local skill copies for isolated agents.
- `CONTEXT.md` - domain glossary for this workspace.

## Host Startup

Start the observability stack from the host, from the `ros1-otel/` directory:

```bash
docker compose -f docker-compose.observability.yml up -d
```

Start the agent dev container from the host:

```bash
docker compose -f docker-compose.agent.yml up -d --build
docker compose -f docker-compose.agent.yml exec agent bash
```

Before implementation work, verify the container boundary:

```bash
docker compose -f docker-compose.agent.yml exec agent scripts/check_agent_sandbox.sh
```

The agent image includes Codex CLI. Provide authentication at runtime, not in the image:

```bash
export OPENAI_API_KEY="..."
docker compose -f docker-compose.agent.yml up -d --build
docker compose -f docker-compose.agent.yml exec agent codex --version
```

Alternatively, run `codex --login` inside the container. The compose file sets `HOME=/workspace/ros1-otel/.home`, and `.home/` is ignored so CLI login state is not committed.

## Live Pipeline

Build the catkin workspace inside the agent container:

```bash
source /opt/ros/noetic/setup.bash
cd catkin_ws
catkin build --catkin-make-args run_tests
source devel/setup.bash
```

Launch the live telemetry pipeline:

```bash
roslaunch gpio_node pipeline.launch
```

The launch file starts:

- `grpc_stub_server`
- `gpio_node`
- `charge_control`
- `grpc_client`
- `health_monitor`
- `monitoring_aggregator`

The default OpenTelemetry endpoints are:

- Python OTLP HTTP: `http://otel-collector:4318`
- C++ OTLP gRPC: `otel-collector:4317`

## Observability

The OpenTelemetry Collector receives OTLP traces, metrics, and logs.

- Traces: Jaeger at `http://localhost:16686`
- Metrics: Prometheus at `http://localhost:9090`
- Logs: Elasticsearch with Kibana at `http://localhost:5601`
- Dashboards: Grafana at `http://localhost:3000`

Grafana provisions the live pipeline and host metrics dashboards from `observability/grafana/dashboards/`.

## Developer Checks

From the host:

```bash
docker compose -f docker-compose.agent.yml exec agent scripts/dev_check.sh
```

Inside the agent container:

```bash
scripts/dev_check.sh
```

`scripts/dev_check.sh` runs:

1. `scripts/check_agent_sandbox.sh`
2. live pipeline source-layout checks
3. `catkin build --catkin-make-args run_tests`
4. `catkin_test_results catkin_ws/build`
5. `roslaunch --files gpio_node pipeline.launch`

For a fast structural check:

```bash
./init.sh --check
```

Running `./init.sh` delegates to `scripts/dev_check.sh`.
