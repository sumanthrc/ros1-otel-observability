# Telemetry Slice UI Verification

Run the automated verifier first:

```bash
RUN_ID="baseline-$(date +%s)" scripts/verify_telemetry_slice.sh
```

Use the printed `RUN_ID` in the UI checks below.

## Jaeger

Open Jaeger at `http://localhost:16686` from the Docker host, or use the service URL `http://jaeger:16686` from the agent container network.

1. Select service `ros1_otel_service_client`.
2. Search traces with a lookback that includes the verifier run.
3. Open the trace containing tag `run_id=<RUN_ID>`.
4. Confirm the trace has at least two spans: the Python service client root span and the C++ service server child span.
5. Select service `ros1_otel_topic_publisher` and repeat the trace search for `run_id=<RUN_ID>`.
6. Confirm the topic trace has at least two spans: the Python topic publisher root span and the C++ topic subscriber child span.
7. Select service `ros1_otel_action_client` and repeat the trace search for `run_id=<RUN_ID>`.
8. Confirm the action trace has at least three spans: the Python action client root span plus C++ action server child spans for goal handling and execution.

Expected service name:

```text
ros1_otel_service_client
ros1_otel_topic_publisher
ros1_otel_action_client
```

Expected tag:

```text
run_id=<RUN_ID>
```

## Grafana and Loki

Open Grafana at `http://localhost:3000` from the Docker host. Use Explore with the Loki datasource.

The provisioned dashboard is in **Dashboards** -> **ROS 1 OTel** -> **ROS 1 Telemetry Slice**. It contains panels for `/telemetry_echo` request count, service latency, node heartbeat freshness, and ROS 1 OTel logs filtered to `service_namespace="ros1-otel"`.

Run this LogQL query:

```logql
{service_namespace="ros1-otel"} |= "<RUN_ID>"
```

Confirm at least one ROS log line appears for the verifier run. Traced log lines should include:

```text
[trace_id=<32 lowercase hex chars> span_id=<16 lowercase hex chars>]
```

For the topic slice, the logs should include:

```text
Telemetry topic published run_id=<RUN_ID>
Telemetry topic message received run_id=<RUN_ID>
```

For the action slice, the logs should include:

```text
Telemetry action succeeded run_id=<RUN_ID>
Telemetry action goal received run_id=<RUN_ID>
Telemetry action executing run_id=<RUN_ID>
```

The same check can be run from the agent container with Loki directly:

```bash
curl -fsSG \
  --data-urlencode 'query={service_namespace="ros1-otel"} |= "<RUN_ID>"' \
  http://loki:3100/loki/api/v1/query_range
```

## Prometheus

Open Prometheus at `http://localhost:9090` from the Docker host, or use `http://prometheus:9090` from the agent container network.

Run these PromQL queries:

```promql
ros1_otel_ros_service_requests_total{service="/telemetry_echo"}
```

```promql
ros1_otel_ros_service_latency_seconds{service="/telemetry_echo"}
```

```promql
ros1_otel_ros_topic_messages_total{topic="/telemetry_topic"}
```

```promql
ros1_otel_ros_topic_latency_seconds{topic="/telemetry_topic"}
```

```promql
ros1_otel_ros_action_goals_total{action="/telemetry_action"}
```

```promql
ros1_otel_ros_action_latency_seconds{action="/telemetry_action"}
```

```promql
ros1_otel_ros_action_status{action="/telemetry_action",status="succeeded"}
```

Optional heartbeat query:

```promql
ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_service_client"}
```

```promql
ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_service_server"}
```

```promql
ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_topic_publisher"}
```

```promql
ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_topic_subscriber"}
```

```promql
ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_action_client"}
```

```promql
ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_action_server"}
```

Expected result: each required service query returns at least one time series after a successful verifier run. Each heartbeat query should return a Unix timestamp value for the latest observed heartbeat from that node.

In Grafana, use Explore with the Prometheus datasource and run the same PromQL queries. For heartbeat freshness, this query shows seconds since the latest client heartbeat:

```promql
time() - ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_service_client"}
```

Use the server node label for the C++ service server:

```promql
time() - ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_service_server"}
```

Use the topic node labels for the topic propagation slice:

```promql
time() - ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_topic_publisher"}
```

```promql
time() - ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_topic_subscriber"}
```

Use the action node labels for the action propagation slice:

```promql
time() - ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_action_client"}
```

```promql
time() - ros1_otel_ros_node_heartbeat_unixtime{node="ros1_otel_action_server"}
```

## Rosbag Topic Replay

Run the deterministic verifier first:

```bash
scripts/verify_bag_topic_replay.sh
```

By default it performs a bounded Verification Replay of 10 messages from the default Base Status Topic, validates the Replay Manifest against the source rosbag, and queries Jaeger, Loki, Prometheus, and Grafana datasource paths for replay evidence. Override the bound with `REPLAY_LIMIT=<count>` when a shorter or longer verification run is needed.

Run the bag replayer from the workspace:

```bash
source /opt/ros/noetic/setup.bash
source catkin_ws/devel/setup.bash
catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py \
  --bag exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag \
  --topic /status/base_status \
  --manifest .ros/bag-replay-status_base_status-latest.json
```

This is a plain executable invocation; it does not require `roscore`, `rosrun`, `rostopic`, or ROS topic subscribers. By default it replays the first 10 `/status/base_status` messages from:

```text
exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag
```

The source topic remains `/status/base_status`; telemetry is emitted directly from the replay process rather than republishing base status messages to ROS.

The command writes the latest manifest to:

```text
.ros/bag-replay-status_base_status-latest.json
```

Use `root_trace_id` from the manifest for UI correlation.

In Jaeger, select service `ros1_otel_bag_replayer` and search recent traces. Open the trace whose trace ID matches the manifest `root_trace_id`. It should contain the root `bag replay topic` span and one `bag replay publish message` span per replayed manifest message.

In Grafana Explore with Loki, query:

```logql
{service_namespace="ros1-otel"} | trace_id="<root_trace_id>"
```

To verify an individual manifest message, add its `payload_hash`:

```logql
{service_namespace="ros1-otel"} | trace_id="<root_trace_id>" |= "<payload_hash>"
```

In Prometheus or Grafana Explore with the Prometheus datasource, query:

```promql
ros1_otel_rosbag_replay_messages_total{bag_path="/workspace/ros1-otel/exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag",original_topic="/status/base_status",instrumented_topic="/telemetry_bag/status/base_status",status="ok"}
```

```promql
ros1_otel_rosbag_replay_duration_seconds{bag_path="/workspace/ros1-otel/exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag",original_topic="/status/base_status",instrumented_topic="/telemetry_bag/status/base_status"}
```

```promql
ros1_otel_rosbag_replay_failures_total{bag_path="/workspace/ros1-otel/exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag",original_topic="/status/not_base_status",instrumented_topic="/telemetry_bag/status/not_base_status",failure_type="validation"}
```

```promql
ros1_otel_rosbag_replay_processing_latency_seconds{bag_path="/workspace/ros1-otel/exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag",original_topic="/status/base_status",instrumented_topic="/telemetry_bag/status/base_status"}
```

The provisioned replay dashboard is in **Dashboards** -> **ROS 1 OTel** -> **ROS 1 Rosbag Replay**, or directly at:

```text
http://localhost:3000/d/ros1-rosbag-replay/rosbag-replay
```

The replay dashboard contains Prometheus panels for replay message count, duration, processing latency, and failures; a Loki panel filtered by `trace_id`; and a Jaeger trace panel using the `replay_trace_id` variable. The deterministic verifier checks the dashboard API path and those datasource-backed replay queries, not only Grafana health.

Cross-check the manifest against the source rosbag:

```bash
source /opt/ros/noetic/setup.bash
python3 scripts/check_bag_manifest.py .ros/bag-replay-status_base_status-latest.json
```

Expected result: the manifest `message_count`, `bag_index`, `bag_stamp`, and `payload_hash` entries match the first replayed records from the bag. The manifest does not store serialized payload bytes.
