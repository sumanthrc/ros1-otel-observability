#!/usr/bin/env python3
import argparse
import hashlib
import json
import sys

import rosbag


def payload_hash(serialized_payload: bytes) -> str:
    return hashlib.sha256(serialized_payload).hexdigest()


def bag_time_to_float(stamp) -> float:
    return float(stamp.secs) + float(stamp.nsecs) / 1_000_000_000.0


def fail(message: str) -> int:
    print(f"manifest check failed: {message}", file=sys.stderr)
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Cross-check a bag replay manifest against the source rosbag.")
    parser.add_argument("manifest")
    args = parser.parse_args()

    with open(args.manifest, encoding="utf-8") as manifest_file:
        manifest = json.load(manifest_file)

    bag_path = manifest["bag_path"]
    topic = manifest["original_topic"]
    expected_count = int(manifest["message_count"])
    expected_messages = manifest["messages"]
    observed = []

    if len(expected_messages) != expected_count:
        return fail(
            f"manifest contains {len(expected_messages)} messages, message_count is {expected_count}"
        )

    with rosbag.Bag(bag_path) as bag:
        for bag_index, (_topic, raw_message, stamp) in enumerate(
            bag.read_messages(topics=[topic], raw=True)
        ):
            if bag_index >= expected_count:
                break
            observed.append(
                {
                    "bag_index": bag_index,
                    "sequence": bag_index,
                    "bag_stamp": bag_time_to_float(stamp),
                    "bag_timestamp": bag_time_to_float(stamp),
                    "message_type": raw_message[0],
                    "payload_hash": payload_hash(raw_message[1]),
                }
            )

    if len(observed) != expected_count:
        return fail(
            f"bag yielded {len(observed)} messages, manifest expected {expected_count}"
        )

    for expected, actual in zip(expected_messages, observed):
        if expected["bag_index"] != actual["bag_index"]:
            return fail(
                f"bag_index mismatch expected {expected['bag_index']} actual {actual['bag_index']}"
            )
        if expected["sequence"] != actual["sequence"]:
            return fail(
                f"sequence mismatch for index {actual['bag_index']} expected {expected['sequence']} actual {actual['sequence']}"
            )
        if abs(float(expected["bag_stamp"]) - actual["bag_stamp"]) > 0.000001:
            return fail(
                f"bag_stamp mismatch for index {actual['bag_index']}"
            )
        if abs(float(expected["bag_timestamp"]) - actual["bag_timestamp"]) > 0.000001:
            return fail(
                f"bag_timestamp mismatch for index {actual['bag_index']}"
            )
        if expected["message_type"] != actual["message_type"]:
            return fail(
                f"message_type mismatch for index {actual['bag_index']}"
            )
        if expected["payload_hash"] != actual["payload_hash"]:
            return fail(
                f"payload_hash mismatch for index {actual['bag_index']}"
            )

    print(
        f"manifest check passed: {expected_count} messages match rosbag topic {topic}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
