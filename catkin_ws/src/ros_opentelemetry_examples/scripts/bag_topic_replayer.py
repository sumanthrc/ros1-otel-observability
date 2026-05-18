#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import sys
import time

import rosbag
import rospy
from opentelemetry import trace
from opentelemetry.trace import format_span_id, format_trace_id

import ros_opentelemetry_py as otel
from ros_opentelemetry_examples.msg import BagTopicTelemetry


DEFAULT_LIMIT = 10


def instrumented_topic_for(original_topic: str) -> str:
    return "/telemetry_bag" + original_topic


def bag_time_to_float(stamp) -> float:
    return float(stamp.secs) + float(stamp.nsecs) / 1_000_000_000.0


def payload_hash(serialized_payload: bytes) -> str:
    return hashlib.sha256(serialized_payload).hexdigest()


def manifest_path_for(root_dir: str, original_topic: str, trace_id: str) -> str:
    safe_topic = original_topic.strip("/").replace("/", "_") or "topic"
    return os.path.join(root_dir, ".ros", f"bag-replay-{safe_topic}-{trace_id}.json")


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Replay a rosbag topic with telemetry metadata.")
    parser.add_argument("--bag", required=True, help="Path to the rosbag file.")
    parser.add_argument("--topic", default="/status/base_status", help="Original bag topic to replay.")
    parser.add_argument("--all", action="store_true", help="Replay all messages instead of the first 10.")
    parser.add_argument(
        "--preserve-timing",
        action="store_true",
        help="Sleep between messages using original bag timestamp deltas.",
    )
    parser.add_argument(
        "--manifest",
        default="",
        help="Optional manifest output path. Defaults to .ros/bag-replay-<topic>-<trace_id>.json.",
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv or sys.argv[1:])
    bag_path = os.path.abspath(args.bag)
    if not os.path.exists(bag_path):
        raise FileNotFoundError(f"rosbag not found: {bag_path}")

    rospy.init_node("ros1_otel_bag_replayer", anonymous=True)
    otel.setup_tracer("ros1_otel_bag_replayer")
    otel.record_node_heartbeat("ros1_otel_bag_replayer")
    instrumented_topic = instrumented_topic_for(args.topic)
    publisher = rospy.Publisher(instrumented_topic, BagTopicTelemetry, queue_size=10)

    deadline = time.monotonic() + 20.0
    while publisher.get_num_connections() == 0 and time.monotonic() < deadline:
        if rospy.is_shutdown():
            return 1
        rospy.sleep(0.1)
    if publisher.get_num_connections() == 0:
        rospy.logerr("No subscribers connected for %s", instrumented_topic)
        return 1

    limit = None if args.all else DEFAULT_LIMIT
    replay_mode = "all" if args.all else "first_10"
    messages = []
    first_stamp = None
    last_stamp = None
    previous_stamp = None
    root_trace_id = ""

    tracer = otel.get_tracer("ros1_otel_bag_replayer")
    with tracer.start_as_current_span("bag replay topic") as root_span:
        root_span.set_attribute("original_topic", args.topic)
        root_span.set_attribute("instrumented_topic", instrumented_topic)
        root_span.set_attribute("bag_path", bag_path)
        root_span.set_attribute("replay_mode", replay_mode)
        root_context = root_span.get_span_context()
        root_trace_id = format_trace_id(root_context.trace_id)

        with rosbag.Bag(bag_path) as bag:
            for bag_index, (_topic, raw_message, stamp) in enumerate(
                bag.read_messages(topics=[args.topic], raw=True)
            ):
                if limit is not None and bag_index >= limit:
                    break
                if args.preserve_timing and previous_stamp is not None:
                    sleep_seconds = max(0.0, bag_time_to_float(stamp) - previous_stamp)
                    rospy.sleep(sleep_seconds)
                previous_stamp = bag_time_to_float(stamp)
                message_type, serialized_payload, message_md5 = raw_message[:3]
                message_payload_hash = payload_hash(serialized_payload)
                if first_stamp is None:
                    first_stamp = bag_time_to_float(stamp)
                last_stamp = bag_time_to_float(stamp)

                with tracer.start_as_current_span("bag replay publish message") as span:
                    span.set_attribute("original_topic", args.topic)
                    span.set_attribute("instrumented_topic", instrumented_topic)
                    span.set_attribute("bag_index", bag_index)
                    span.set_attribute("bag_stamp", bag_time_to_float(stamp))
                    span.set_attribute("message_type", message_type)
                    span.set_attribute("message_md5", message_md5)
                    span.set_attribute("payload_hash", message_payload_hash)
                    telemetry_message = BagTopicTelemetry(
                        original_topic=args.topic,
                        instrumented_topic=instrumented_topic,
                        bag_index=bag_index,
                        bag_stamp=stamp,
                        message_type=message_type,
                        message_md5=message_md5,
                        payload_hash=message_payload_hash,
                        trace_metadata=otel.inject_trace_context(),
                    )
                    publisher.publish(telemetry_message)
                    rospy.loginfo(
                        "%sBag topic message published original_topic=%s instrumented_topic=%s bag_index=%d bag_stamp=%.9f payload_hash=%s",
                        otel.trace_prefix(),
                        args.topic,
                        instrumented_topic,
                        bag_index,
                        bag_time_to_float(stamp),
                        message_payload_hash,
                    )
                    otel.emit_log(
                        "Bag topic message published original_topic={} "
                        "instrumented_topic={} bag_index={} bag_stamp={:.9f} "
                        "payload_hash={}".format(
                            args.topic,
                            instrumented_topic,
                            bag_index,
                            bag_time_to_float(stamp),
                            message_payload_hash,
                        )
                    )
                    messages.append(
                        {
                            "bag_index": bag_index,
                            "bag_stamp": bag_time_to_float(stamp),
                            "payload_hash": message_payload_hash,
                        }
                    )

    if not messages:
        rospy.logerr("No messages found for topic %s in %s", args.topic, bag_path)
        return 1

    manifest = {
        "bag_path": bag_path,
        "original_topic": args.topic,
        "instrumented_topic": instrumented_topic,
        "replay_mode": replay_mode,
        "message_count": len(messages),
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
    rospy.loginfo("Bag replay manifest written path=%s", manifest_path)
    rospy.sleep(1.0)
    otel.force_flush()
    print(manifest_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
