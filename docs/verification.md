# Live gpio_node Pipeline Verification

The retained project is the live `gpio_node` pipeline.

## Fast Check

```bash
./init.sh --check
```

This verifies that the required live-pipeline source files and observability configuration are present.

## Developer Check

Inside the agent container:

```bash
scripts/dev_check.sh
```

The check runs the sandbox guard, verifies the live pipeline layout, builds the catkin workspace with package tests, summarizes catkin test results, and asks `roslaunch` to resolve `gpio_node/pipeline.launch`.

## Manual Runtime Check

Start the observability stack from the host:

```bash
docker compose -f docker-compose.observability.yml up -d
```

Open the agent container and build:

```bash
docker compose -f docker-compose.agent.yml exec agent bash
source /opt/ros/noetic/setup.bash
cd /workspace/ros1-otel/catkin_ws
catkin build --catkin-make-args run_tests
source devel/setup.bash
```

Launch the pipeline:

```bash
roslaunch gpio_node pipeline.launch
```

The pipeline expects messages on `/status/base_status`. When messages flow, telemetry should appear as:

- Jaeger service traces for `gpio_node`, `charge_control`, `grpc_client`, `grpc_stub_server`, `health_monitor`, and `monitoring_aggregator`.
- Prometheus metrics with the `ros1_otel_` namespace, including standardized robot gauges, node heartbeat, gRPC failures, charge decisions, and aggregation metrics. See `docs/telemetry-schema.md`.
- Elasticsearch/Kibana logs from OTLP logs and tailed ROS logs.
- Grafana live pipeline panels from `observability/grafana/dashboards/pipeline-overview.json`.
