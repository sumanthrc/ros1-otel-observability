import subprocess
from pathlib import Path


def _workspace_root() -> Path:
    path = Path(__file__).resolve()
    for parent in path.parents:
        if (parent / "init.sh").exists() and (parent / "catkin_ws").exists():
            return parent
    raise AssertionError("workspace root not found")


def test_focused_replay_workspace_has_no_unused_cpp_telemetry_helper_targets():
    root = _workspace_root()

    package_result = subprocess.run(
        ["find", "catkin_ws/src", "-maxdepth", "2", "-name", "package.xml", "-print"],
        cwd=str(root),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=10,
        check=True,
    )
    package_paths = set(package_result.stdout.splitlines())

    assert "catkin_ws/src/ros_opentelemetry_examples/package.xml" in package_paths
    assert "catkin_ws/src/ros_opentelemetry_py/package.xml" in package_paths
    assert "catkin_ws/src/ros_opentelemetry_cpp/package.xml" not in package_paths

    catkin_sources = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (root / "catkin_ws/src").glob("*/CMakeLists.txt")
    )
    package_manifests = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (root / "catkin_ws/src").glob("*/package.xml")
    )
    runtime_verifier = (root / "scripts/verify_bag_topic_replay.sh").read_text(
        encoding="utf-8"
    )

    for removed_target in (
        "ros_opentelemetry_cpp",
        "service_server",
        "topic_subscriber",
        "action_server",
        "bag_topic_subscriber",
        "test_service_server",
    ):
        assert removed_target not in catkin_sources
        assert removed_target not in package_manifests
        assert removed_target not in runtime_verifier

    assert "bag_topic_replayer.py" in runtime_verifier


def test_focused_replay_workspace_has_no_unused_trace_metadata_interfaces():
    root = _workspace_root()

    package_result = subprocess.run(
        ["find", "catkin_ws/src", "-maxdepth", "2", "-name", "package.xml", "-print"],
        cwd=str(root),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=10,
        check=True,
    )
    package_paths = set(package_result.stdout.splitlines())

    assert "catkin_ws/src/ros_opentelemetry_examples/package.xml" in package_paths
    assert "catkin_ws/src/ros_opentelemetry_py/package.xml" in package_paths
    assert "catkin_ws/src/ros_opentelemetry_interfaces/package.xml" not in package_paths

    active_catkin_metadata = "\n".join(
        path.read_text(encoding="utf-8")
        for pattern in ("*/CMakeLists.txt", "*/package.xml")
        for path in (root / "catkin_ws/src").glob(pattern)
    )
    assert "ros_opentelemetry_interfaces" not in active_catkin_metadata
    assert "TraceMetadata" not in active_catkin_metadata

    replay_verifier = (root / "scripts/verify_bag_topic_replay.sh").read_text(
        encoding="utf-8"
    )
    assert "bag_topic_replayer.py" in replay_verifier
    assert "trace_id" in replay_verifier
    assert "span" in replay_verifier
