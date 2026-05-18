# ROS Observability

This context defines the language used for bringing OpenTelemetry-style observability into ROS-based robot applications.

## Language

**ROS 1 Telemetry Workspace**:
A native ROS 1 workspace that provides ROS 1-specific observability packages for robot applications.
_Avoid_: ROS 1 adapter workspace, ROS 2 compatibility workspace, reused ROS 2 workspace

**Trace Context Carrier**:
A message field that carries distributed trace context across ROS communication boundaries.
_Avoid_: Metadata blob, tracing payload

**Telemetry Slice**:
A minimal end-to-end scenario that demonstrates trace, metric, and log correlation across ROS communication boundaries.
_Avoid_: Small slice, demo-only port, partial setup

**Rosbag Telemetry Replayer**:
A ROS 1-compatible process that reads every selected message from a rosbag and emits telemetry describing their replay and processing without requiring a ROS master or republishing the robot topic stream by default.
_Avoid_: Bag demo, telemetry publisher, synthetic replay slice, robot stream simulator, rosrun-only node

**Base Status Topic**:
The ROS 1 bag topic containing mobile base status messages for replay telemetry.
_Avoid_: Status topic, base topic, bag topic, nearest status topic, typo fallback topic

**Base Status Fields**:
The conservative set of scalar mobile base status values that are safe to attach to telemetry.
_Avoid_: All message fields, raw message dump, base status payload, serialized message data

**Correlated Replay Log**:
A structured replay log entry that includes active trace and span identifiers for lookup in the observability stack.
_Avoid_: Native ROS log requirement, direct Loki log, stdout-only log, telemetry print, unstructured trace log

**Replay Processing Latency**:
The wall-clock time the replayer spends processing one selected rosbag message.
_Avoid_: Bag timestamp age, replay lag, message age

**Replay Timing**:
The original inter-message timing from a rosbag that controls the pace of telemetry replay.
_Avoid_: Fast extraction, batch processing, untimed replay

**Verification Replay**:
A bounded rosbag replay used to prove telemetry signals without processing the full selected topic.
_Avoid_: Production replay, full replay, shortcut demo

**Replay Trace ID**:
The trace identifier for a rosbag replay run and the canonical key for correlating its traces, logs, metrics, and manifest.
_Avoid_: Run ID, replay ID, verification ID

**Replay Manifest**:
A structured summary of a rosbag replay run used to correlate telemetry backend queries.
_Avoid_: Debug dump, full message export, replay log

**Telemetry Replay**:
A rosbag replay run that successfully emits telemetry to the configured OpenTelemetry Collector.
_Avoid_: Offline bag scan, local-only replay, exporterless replay

**Replay Dashboard**:
A Grafana dashboard that visualizes rosbag replay logs, metrics, and traces through Loki, Prometheus, and Jaeger datasources.
_Avoid_: Backend health page, single-signal dashboard, static dashboard stub

**Live Topic Telemetry**:
Telemetry emitted from indefinitely running ROS topics outside the rosbag replay testing flow.
_Avoid_: Live replay, production rosbag replay, continuous bag replay

**ROS Telemetry Helper Package**:
A reusable ROS 1 package that provides OpenTelemetry setup, trace context helpers, metrics helpers, or ROS log correlation.
_Avoid_: Demo package, sample code, rosbag-specific helper

**Obsolete Demo Flow**:
A service, topic, action, or sample ROS flow kept only to demonstrate telemetry before the rosbag replay focus.
_Avoid_: Telemetry requirement, production flow, reusable helper

**Service Telemetry Metrics**:
The first app-level metric set for ROS service request count, service latency, and node health or heartbeat freshness.
_Avoid_: Full ROS metrics, automatic callback instrumentation

## Relationships

- A **ROS 1 Telemetry Workspace** defines a **Trace Context Carrier**
- A **Telemetry Slice** proves a **Trace Context Carrier** in a running ROS flow
- A ROS message, service, or action includes a **Trace Context Carrier** explicitly when cross-node trace propagation is required
- A **Telemetry Slice** reports **Service Telemetry Metrics**
- A **Rosbag Telemetry Replayer** reads the **Base Status Topic**
- A **Rosbag Telemetry Replayer** emits telemetry for each replayed base status message
- A **Rosbag Telemetry Replayer** may attach **Base Status Fields** to emitted telemetry
- A **Rosbag Telemetry Replayer** emits **Correlated Replay Logs**
- A **Rosbag Telemetry Replayer** preserves **Replay Timing**
- A **Verification Replay** preserves **Replay Timing**
- A **Rosbag Telemetry Replayer** reports **Replay Processing Latency**
- A **Rosbag Telemetry Replayer** does not republish the **Base Status Topic** by default
- A **Rosbag Telemetry Replayer** does not require a ROS master
- A **Rosbag Telemetry Replayer** is invoked as a plain executable
- A **Rosbag Telemetry Replayer** must not replace a missing **Base Status Topic** with an unrelated topic
- A **Replay Trace ID** identifies one **Rosbag Telemetry Replayer** run
- A **Replay Manifest** records the **Replay Trace ID**
- A **Telemetry Replay** requires the OpenTelemetry Collector
- A **Replay Dashboard** visualizes **Telemetry Replay**
- **Live Topic Telemetry** does not use rosbag replay-run identifiers
- A **ROS Telemetry Helper Package** may support a **Rosbag Telemetry Replayer**
- An **Obsolete Demo Flow** is not part of the rosbag replay target

## Example dialogue

> **Dev:** "Can the **ROS 1 Telemetry Workspace** use the ROS 2 packages directly?"
> **Domain expert:** "No — it reimplements the observability packages natively for ROS 1."
>
> **Dev:** "Should we port the whole ROS 2 example first?"
> **Domain expert:** "No — first build a **Telemetry Slice** and extend from there."
>
> **Dev:** "Can trace context move through existing ROS 1 headers automatically?"
> **Domain expert:** "No — cross-node trace propagation requires an explicit **Trace Context Carrier**."
>
> **Dev:** "Are we auto-instrumenting every ROS callback in the first version?"
> **Domain expert:** "No — the first version reports **Service Telemetry Metrics**."
>
> **Dev:** "Does the rosbag pipeline need a separate subscriber node to prove propagation?"
> **Domain expert:** "No — the production target is a single **Rosbag Telemetry Replayer** for the **Base Status Topic**."
>
> **Dev:** "Should replay telemetry include every field from the base status message?"
> **Domain expert:** "No — only **Base Status Fields** should be attached."
>
> **Dev:** "Should the replayer send logs straight to Loki?"
> **Domain expert:** "No — it should emit **Correlated Replay Logs** to the collector and let the collector route them."
>
> **Dev:** "Is latency the age of the bag message?"
> **Domain expert:** "No — **Replay Processing Latency** is the time spent processing the message during replay."
>
> **Dev:** "Should the replayer process the bag as fast as possible?"
> **Domain expert:** "No — it should preserve **Replay Timing**."
>
> **Dev:** "Does verification need to replay the full base status topic?"
> **Domain expert:** "No — a **Verification Replay** can be bounded while preserving timing."
>
> **Dev:** "Does replay mean publishing base status messages back into ROS?"
> **Domain expert:** "No — the **Rosbag Telemetry Replayer** reads them for telemetry extraction by default."
>
> **Dev:** "Does the replayer need `roscore`?"
> **Domain expert:** "No — the **Rosbag Telemetry Replayer** runs without a ROS master."
>
> **Dev:** "Should operators launch the replayer with `rosrun`?"
> **Domain expert:** "No — the **Rosbag Telemetry Replayer** is invoked as a plain executable."
>
> **Dev:** "Can the replayer use another status topic if the base status topic is missing?"
> **Domain expert:** "No — the **Base Status Topic** is strict."
>
> **Dev:** "Do we need a separate run identifier in addition to the trace ID?"
> **Domain expert:** "No — the **Replay Trace ID** is the canonical correlation key."
>
> **Dev:** "Is the manifest just a debug dump?"
> **Domain expert:** "No — the **Replay Manifest** is the structured replay summary used for telemetry correlation."
>
> **Dev:** "Can a replay succeed when the collector is unavailable?"
> **Domain expert:** "No — a **Telemetry Replay** requires the collector."
>
> **Dev:** "Is Grafana verification just checking that Grafana is up?"
> **Domain expert:** "No — Grafana should expose a **Replay Dashboard** backed by Loki, Prometheus, and Jaeger."
>
> **Dev:** "Does the live ROS topic use case need replay identifiers?"
> **Domain expert:** "No — **Live Topic Telemetry** runs indefinitely without replay-run identifiers."
>
> **Dev:** "Should we delete all telemetry helper packages when removing demos?"
> **Domain expert:** "No — keep **ROS Telemetry Helper Packages** and remove **Obsolete Demo Flows**."

## Flagged ambiguities

- "separate workspace" was clarified to mean **ROS 1 Telemetry Workspace**, not a mixed ROS 1/ROS 2 workspace.
- "small slice" was clarified to mean **Telemetry Slice**, not an incomplete package port.
- "rosbag telemetry pipeline" was clarified to mean a single **Rosbag Telemetry Replayer**, not a publisher/subscriber **Telemetry Slice**.
- "run identifier" was clarified to mean **Replay Trace ID**, not a separate run ID.
