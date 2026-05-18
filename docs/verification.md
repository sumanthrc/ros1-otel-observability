# Rosbag Topic Replay Verification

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
