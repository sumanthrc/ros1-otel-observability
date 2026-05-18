#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import sys
import time
import uuid
from urllib import error, request

import rosbag
from opentelemetry import trace
from opentelemetry.trace import format_span_id, format_trace_id

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bag_replay_telemetry as otel


DEFAULT_LIMIT = 10
DEFAULT_TOPIC = "/status/base_status"
DEFAULT_EXPORTER_TIMEOUT_SECONDS = 2.0
SAFE_SCALAR_SLOT_TYPES = {
    "bool",
    "byte",
    "char",
    "float32",
    "float64",
    "double",
    "int8",
    "int16",
    "int32",
    "int64",
    "string",
    "uint8",
    "uint16",
    "uint32",
    "uint64",
}


def env_int(name: str, default: int) -> int:
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{name} must be an integer: {value}") from exc


def env_float(name: str, default: float) -> float:
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        return float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{name} must be a number: {value}") from exc


def instrumented_topic_for(original_topic: str) -> str:
    return "/telemetry_bag" + original_topic


def bag_time_to_float(stamp) -> float:
    return float(stamp.secs) + float(stamp.nsecs) / 1_000_000_000.0


def payload_hash(serialized_payload: bytes) -> str:
    return hashlib.sha256(serialized_payload).hexdigest()


def extract_base_status_fields(raw_message) -> dict:
    if len(raw_message) < 5:
        return {}
    _message_type, serialized_payload, _message_md5, _position, message_class = raw_message[:5]
    try:
        message = message_class()
        message.deserialize(serialized_payload)
    except Exception:
        return {}

    slots = getattr(message, "__slots__", [])
    slot_types = getattr(message, "_slot_types", [])
    fields = {}
    for name, slot_type in zip(slots, slot_types):
        if slot_type not in SAFE_SCALAR_SLOT_TYPES:
            continue
        value = getattr(message, name, None)
        if isinstance(value, bool):
            fields[name] = value
        elif isinstance(value, int) and not isinstance(value, bool):
            fields[name] = value
        elif isinstance(value, float):
            fields[name] = value
        elif isinstance(value, str):
            fields[name] = value
    return fields


def manifest_path_for(root_dir: str, original_topic: str, trace_id: str) -> str:
    safe_topic = original_topic.strip("/").replace("/", "_") or "topic"
    return os.path.join(root_dir, ".ros", f"bag-replay-{safe_topic}-{trace_id}.json")


def prometheus_label_selector(**labels: str) -> str:
    return ",".join(f'{key}="{value}"' for key, value in labels.items())


def backend_query_hints(
    trace_id: str,
    bag_path: str,
    original_topic: str,
    instrumented_topic: str,
    messages: list,
) -> dict:
    selector = prometheus_label_selector(
        bag_path=bag_path,
        original_topic=original_topic,
        instrumented_topic=instrumented_topic,
    )
    ok_selector = prometheus_label_selector(
        bag_path=bag_path,
        original_topic=original_topic,
        instrumented_topic=instrumented_topic,
        status="ok",
    )
    failure_selector = prometheus_label_selector(
        bag_path=bag_path,
        original_topic=original_topic,
        instrumented_topic=instrumented_topic,
        failure_type="validation",
    )
    logql = f'{{service_name="ros1_otel_bag_replayer"}} | trace_id="{trace_id}"'
    first_message_logql = logql
    if messages:
        first_message_logql = f'{logql} |= "{messages[0]["payload_hash"]}"'
    return {
        "jaeger": {
            "trace_id": trace_id,
            "api_path": f"/api/traces/{trace_id}",
        },
        "loki": {
            "trace_id": trace_id,
            "logql": logql,
            "first_message_logql": first_message_logql,
        },
        "prometheus": {
            "messages_total": f"ros1_otel_rosbag_replay_messages_total{{{ok_selector}}}",
            "failures_total": f"ros1_otel_rosbag_replay_failures_total{{{failure_selector}}}",
            "duration_seconds": f"ros1_otel_rosbag_replay_duration_seconds{{{selector}}}",
            "processing_latency_seconds": (
                f"ros1_otel_rosbag_replay_processing_latency_seconds{{{selector}}}"
            ),
        },
        "grafana": {
            "dashboard_uid": "ros1-rosbag-replay",
            "dashboard_api_path": "/api/dashboards/uid/ros1-rosbag-replay",
            "dashboard_path": "/d/ros1-rosbag-replay/rosbag-replay",
            "prometheus_datasource_uid": "Prometheus",
            "loki_datasource_uid": "Loki",
            "prometheus_proxy_api_path": (
                "/api/datasources/proxy/uid/Prometheus/api/v1/query"
            ),
            "loki_proxy_api_path": (
                "/api/datasources/proxy/uid/Loki/loki/api/v1/query_range"
            ),
        },
    }


def bag_contains_topic(bag, topic: str) -> bool:
    return topic in bag.get_type_and_topic_info()[1]


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Replay a rosbag topic with telemetry metadata.")
    parser.add_argument(
        "--bag",
        default=os.environ.get("BAG_PATH"),
        help="Path to the rosbag file. Defaults to BAG_PATH.",
    )
    parser.add_argument(
        "--topic",
        default=os.environ.get("BAG_TOPIC", DEFAULT_TOPIC),
        help="Original bag topic to replay. Defaults to BAG_TOPIC or /status/base_status.",
    )
    parser.add_argument("--all", action="store_true", help="Replay all messages instead of the first 10.")
    parser.add_argument(
        "--limit",
        type=int,
        default=env_int("REPLAY_LIMIT", DEFAULT_LIMIT),
        help="Maximum number of selected topic messages to process. Defaults to REPLAY_LIMIT or 10.",
    )
    parser.add_argument(
        "--preserve-timing",
        action="store_true",
        default=True,
        help="Sleep between messages using original bag timestamp deltas. This is the default.",
    )
    parser.add_argument(
        "--no-preserve-timing",
        dest="preserve_timing",
        action="store_false",
        help="Process selected messages without sleeping between original bag timestamp deltas.",
    )
    parser.add_argument(
        "--manifest",
        default="",
        help="Optional manifest output path. Defaults to .ros/bag-replay-<topic>-<trace_id>.json.",
    )
    parser.add_argument(
        "--otlp-endpoint",
        default=None,
        help="Base OpenTelemetry Collector OTLP HTTP endpoint. Overrides OTEL_EXPORTER_OTLP_ENDPOINT.",
    )
    parser.add_argument(
        "--otlp-traces-endpoint",
        default=None,
        help="Trace exporter endpoint. Overrides OTEL_EXPORTER_OTLP_TRACES_ENDPOINT.",
    )
    parser.add_argument(
        "--otlp-metrics-endpoint",
        default=None,
        help="Metric exporter endpoint. Overrides OTEL_EXPORTER_OTLP_METRICS_ENDPOINT.",
    )
    parser.add_argument(
        "--otlp-logs-endpoint",
        default=None,
        help="Log exporter endpoint. Overrides OTEL_EXPORTER_OTLP_LOGS_ENDPOINT.",
    )
    parser.add_argument(
        "--exporter-timeout-seconds",
        type=float,
        default=env_float(
            "ROS1_OTEL_EXPORTER_TIMEOUT_SECONDS", DEFAULT_EXPORTER_TIMEOUT_SECONDS
        ),
        help=(
            "Bounded timeout for configured exporter reachability checks and OTLP "
            "exporters. Defaults to ROS1_OTEL_EXPORTER_TIMEOUT_SECONDS or 2 seconds."
        ),
    )
    return parser.parse_args(argv)


def apply_exporter_endpoint_overrides(args) -> None:
    endpoint_args = {
        "OTEL_EXPORTER_OTLP_ENDPOINT": args.otlp_endpoint,
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": args.otlp_traces_endpoint,
        "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT": args.otlp_metrics_endpoint,
        "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT": args.otlp_logs_endpoint,
    }
    for name, value in endpoint_args.items():
        if value:
            os.environ[name] = value


def telemetry_setup_diagnostics() -> dict:
    return {
        "otlp_endpoint": os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"),
        "otlp_traces_endpoint": os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"),
        "otlp_metrics_endpoint": os.environ.get("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"),
        "otlp_logs_endpoint": os.environ.get("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"),
    }


def telemetry_disabled() -> bool:
    return os.environ.get("OTEL_SDK_DISABLED", "").lower() in {"true", "1", "yes"}


def configured_exporter_paths(args) -> dict:
    base_endpoint = args.otlp_endpoint or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    endpoints = {
        "traces": args.otlp_traces_endpoint
        or os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"),
        "metrics": args.otlp_metrics_endpoint
        or os.environ.get("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"),
        "logs": args.otlp_logs_endpoint
        or os.environ.get("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"),
    }
    if base_endpoint:
        for signal, endpoint in list(endpoints.items()):
            if endpoint is None:
                endpoints[signal] = f"{base_endpoint.rstrip('/')}/v1/{signal}"
    return {signal: endpoint for signal, endpoint in endpoints.items() if endpoint}


def check_configured_exporter_paths(args) -> tuple:
    if telemetry_disabled():
        return True, ""
    for signal, endpoint in configured_exporter_paths(args).items():
        headers = {"Content-Type": "application/x-protobuf"}
        data = b""
        if signal == "logs":
            headers = {"Content-Type": "application/json"}
            data = json.dumps({"resourceLogs": []}).encode("utf-8")
        http_request = request.Request(
            endpoint,
            data=data,
            headers=headers,
            method="POST",
        )
        try:
            with request.urlopen(http_request, timeout=args.exporter_timeout_seconds):
                pass
        except error.HTTPError:
            continue
        except Exception as exc:
            return (
                False,
                "Telemetry Replay requires the OpenTelemetry Collector; "
                f"unreachable exporter path for {signal}: {endpoint} ({exc})",
            )
    return True, ""


def setup_replay_telemetry(exporter_timeout_seconds: float) -> None:
    try:
        otel.setup_tracer(
            "ros1_otel_bag_replayer",
            exporter_timeout_seconds=exporter_timeout_seconds,
        )
    except TypeError:
        otel.setup_tracer("ros1_otel_bag_replayer")


def current_trace_id() -> str:
    span_context = trace.get_current_span().get_span_context()
    if span_context.is_valid:
        return format_trace_id(span_context.trace_id)
    return uuid.uuid4().hex


def emit_replay_log(message: str, **fields) -> None:
    span_context = trace.get_current_span().get_span_context()
    log_record = {"message": message, **fields}
    if span_context.is_valid:
        log_record["trace_id"] = format_trace_id(span_context.trace_id)
        log_record["span_id"] = format_span_id(span_context.span_id)
    print(json.dumps(log_record, sort_keys=True))
    try:
        otel.emit_log(log_record)
    except Exception:
        pass


def record_replay_failure(
    bag_path: str,
    original_topic: str,
    instrumented_topic: str,
    failure_type: str,
    count: int = 1,
) -> None:
    try:
        otel.record_bag_topic_failure(
            bag_path, original_topic, instrumented_topic, failure_type, count=count
        )
    except Exception:
        pass


def main(argv=None) -> int:
    args = parse_args(argv or sys.argv[1:])
    apply_exporter_endpoint_overrides(args)
    if args.limit < 1:
        print(f"message limit must be positive: {args.limit}", file=sys.stderr)
        return 2
    if not args.bag:
        print("rosbag path is required via --bag or BAG_PATH", file=sys.stderr)
        return 2
    bag_path = os.path.abspath(args.bag)
    if not os.path.isfile(bag_path):
        print(f"invalid rosbag path: {bag_path}", file=sys.stderr)
        return 2

    instrumented_topic = instrumented_topic_for(args.topic)
    exporter_paths_reachable, exporter_error = check_configured_exporter_paths(args)
    if not exporter_paths_reachable:
        print(exporter_error, file=sys.stderr)
        return 1

    limit = None if args.all else args.limit
    replay_mode = "all" if args.all else f"first_{args.limit}"
    messages = []
    first_stamp = None
    last_stamp = None
    previous_stamp = None
    root_trace_id = ""
    source_gap_seconds = []
    sleep_seconds = []
    replay_duration_seconds = 0.0

    with rosbag.Bag(bag_path) as bag:
        setup_replay_telemetry(args.exporter_timeout_seconds)
        otel.record_node_heartbeat("ros1_otel_bag_replayer")
        if not bag_contains_topic(bag, args.topic):
            record_replay_failure(bag_path, args.topic, instrumented_topic, "validation")
            try:
                otel.force_flush()
            except Exception:
                pass
            print(
                f"configured base status topic not found in bag: {args.topic}",
                file=sys.stderr,
            )
            return 1

        tracer = otel.get_tracer("ros1_otel_bag_replayer")
        replay_started = time.monotonic()
        with tracer.start_as_current_span("bag replay topic") as root_span:
            root_span.set_attribute("original_topic", args.topic)
            root_span.set_attribute("instrumented_topic", instrumented_topic)
            root_span.set_attribute("bag_path", bag_path)
            root_span.set_attribute("replay_mode", replay_mode)
            root_span.set_attribute("replay_timing.preserve_timing", args.preserve_timing)
            root_trace_id = current_trace_id()
            record_replay_failure(
                bag_path, args.topic, instrumented_topic, "validation", count=0
            )
            emit_replay_log(
                "Bag replay started",
                event="replay-start",
                original_topic=args.topic,
                instrumented_topic=instrumented_topic,
                replay_mode=replay_mode,
                telemetry_setup=telemetry_setup_diagnostics(),
            )
            for bag_index, (_topic, raw_message, stamp) in enumerate(
                bag.read_messages(topics=[args.topic], raw=True)
            ):
                if limit is not None and bag_index >= limit:
                    break
                bag_stamp = bag_time_to_float(stamp)
                if previous_stamp is not None:
                    source_gap = round(bag_stamp - previous_stamp, 9)
                    selected_sleep = max(0.0, source_gap) if args.preserve_timing else 0.0
                    source_gap_seconds.append(source_gap)
                    sleep_seconds.append(round(selected_sleep, 9))
                    if selected_sleep:
                        time.sleep(selected_sleep)
                previous_stamp = bag_stamp
                processing_started = time.monotonic()
                message_type, serialized_payload, message_md5 = raw_message[:3]
                message_payload_hash = payload_hash(serialized_payload)
                payload_size_bytes = len(serialized_payload)
                base_status_fields = extract_base_status_fields(raw_message)
                if first_stamp is None:
                    first_stamp = bag_stamp
                last_stamp = bag_stamp

                with tracer.start_as_current_span("bag replay publish message") as span:
                    span.set_attribute("original_topic", args.topic)
                    span.set_attribute("instrumented_topic", instrumented_topic)
                    span.set_attribute("bag_index", bag_index)
                    span.set_attribute("bag_stamp", bag_stamp)
                    span.set_attribute("message_type", message_type)
                    span.set_attribute("message_md5", message_md5)
                    span.set_attribute("payload_hash", message_payload_hash)
                    span.set_attribute("payload_size_bytes", payload_size_bytes)
                    span.set_attribute("message.sequence", bag_index)
                    span.set_attribute("bag.timestamp", bag_stamp)
                    span.set_attribute("ros.message_type", message_type)
                    for field_name, field_value in base_status_fields.items():
                        span.set_attribute(f"base_status.{field_name}", field_value)
                    log_fields = {
                        "event": "message-replayed",
                        "original_topic": args.topic,
                        "instrumented_topic": instrumented_topic,
                        "bag_index": bag_index,
                        "bag_stamp": bag_stamp,
                        "sequence": bag_index,
                        "bag_timestamp": bag_stamp,
                        "payload_hash": message_payload_hash,
                        "payload_size_bytes": payload_size_bytes,
                    }
                    manifest_message = {
                        "bag_index": bag_index,
                        "bag_stamp": bag_stamp,
                        "bag_timestamp": bag_stamp,
                        "message_type": message_type,
                        "payload_hash": message_payload_hash,
                        "payload_size_bytes": payload_size_bytes,
                        "sequence": bag_index,
                    }
                    if base_status_fields:
                        log_fields["base_status_fields"] = base_status_fields
                        manifest_message["base_status_fields"] = base_status_fields
                    emit_replay_log("Bag topic message processed", **log_fields)
                    messages.append(manifest_message)
                    otel.record_bag_topic_message(
                        bag_path, args.topic, instrumented_topic, "ok"
                    )
                    processing_latency_seconds = time.monotonic() - processing_started
                    span.set_attribute(
                        "processing.latency.seconds", processing_latency_seconds
                    )
                    otel.record_bag_topic_latency(
                        bag_path,
                        args.topic,
                        instrumented_topic,
                        processing_latency_seconds,
                    )
            replay_duration_seconds = time.monotonic() - replay_started
            root_span.set_attribute(
                "replay.duration.seconds", replay_duration_seconds
            )
            if messages:
                otel.record_bag_replay_duration(
                    bag_path,
                    args.topic,
                    instrumented_topic,
                    replay_duration_seconds,
                )
                emit_replay_log(
                    "Bag replay completed",
                    event="replay-complete",
                    original_topic=args.topic,
                    instrumented_topic=instrumented_topic,
                    message_count=len(messages),
                )
            else:
                root_span.set_attribute("replay.message_count", 0)
                record_replay_failure(
                    bag_path, args.topic, instrumented_topic, "validation"
                )
                emit_replay_log(
                    "Bag replay failed: no selected messages processed",
                    event="replay-failed",
                    original_topic=args.topic,
                    instrumented_topic=instrumented_topic,
                    failure_type="validation",
                    message_count=0,
                )

    manifest = {
        "base_status_topic": args.topic,
        "bag_path": bag_path,
        "original_topic": args.topic,
        "instrumented_topic": instrumented_topic,
        "replay_mode": replay_mode,
        "replay_timing": {
            "preserve_timing": args.preserve_timing,
            "source_gap_seconds": source_gap_seconds,
            "sleep_seconds": sleep_seconds,
        },
        "telemetry_setup": telemetry_setup_diagnostics(),
        "message_count": len(messages),
        "failure_count": 0 if messages else 1,
        "replay_status": "success" if messages else "failure",
        "duration_seconds": replay_duration_seconds,
        "backend_query_hints": backend_query_hints(
            root_trace_id,
            bag_path,
            args.topic,
            instrumented_topic,
            messages,
        ),
        "replay_trace_id": root_trace_id,
        "root_trace_id": root_trace_id,
        "first_stamp": first_stamp,
        "last_stamp": last_stamp,
        "messages": messages,
    }
    manifest_path = args.manifest or manifest_path_for(
        os.environ.get("ROS1_OTEL_ROOT", os.getcwd()), args.topic, root_trace_id
    )
    os.makedirs(os.path.dirname(manifest_path), exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8") as manifest_file:
        json.dump(manifest, manifest_file, indent=2, sort_keys=True)
        manifest_file.write("\n")
    emit_replay_log(
        "Bag replay manifest written",
        event="replay-manifest-written",
        original_topic=args.topic,
        instrumented_topic=instrumented_topic,
        manifest_path=manifest_path,
        message_count=len(messages),
        replay_trace_id=root_trace_id,
    )
    try:
        otel.force_flush()
    except Exception:
        pass
    if not messages:
        print(
            f"No messages found for topic {args.topic} in {bag_path}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
