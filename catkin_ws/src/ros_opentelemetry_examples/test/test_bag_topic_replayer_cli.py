import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def _workspace_root() -> Path:
    path = Path(__file__).resolve()
    for parent in path.parents:
        if (parent / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag").exists():
            return parent
    raise AssertionError("workspace root not found")


def test_bag_topic_replayer_runs_as_plain_executable_without_ros_master():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    source = replayer.read_text(encoding="utf-8")
    for forbidden in ("rostopic", "rosrun", "rospy.Publisher", "get_num_connections"):
        assert forbidden not in source

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["OTEL_SDK_DISABLED"] = "true"

    with tempfile.TemporaryDirectory() as temp_dir:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--topic",
                "/status/base_status",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
        )

        assert result.returncode == 0, result.stderr + result.stdout
        assert result.stdout.strip().splitlines()[-1] == str(manifest)

        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        assert replay_manifest["original_topic"] == "/status/base_status"
        assert replay_manifest["message_count"] == 10
        assert len(replay_manifest["messages"]) == 10
        assert replay_manifest["root_trace_id"]

        check_result = subprocess.run(
            [sys.executable, str(root / "scripts/check_bag_manifest.py"), str(manifest)],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
        )
        assert check_result.returncode == 0, check_result.stderr + check_result.stdout
