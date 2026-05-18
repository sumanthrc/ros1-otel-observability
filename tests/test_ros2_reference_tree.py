import os
import subprocess
from pathlib import Path


def _workspace_root() -> Path:
    path = Path(__file__).resolve()
    for parent in path.parents:
        if (parent / "init.sh").exists() and (parent / "catkin_ws").exists():
            return parent
    raise AssertionError("workspace root not found")


def test_vendored_ros2_example_tree_is_absent_but_reference_notes_and_replay_verifier_remain():
    root = _workspace_root()

    tree_result = subprocess.run(
        ["find", ".", "-path", "./.git", "-prune", "-o", "-print"],
        cwd=str(root),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=10,
        check=True,
    )

    paths = set(tree_result.stdout.splitlines())
    assert "./ros2-otel-example-setup" not in paths
    assert not any(path.startswith("./ros2-otel-example-setup/") for path in paths)

    notes = root / "docs/reference/ros2-opentelemetry-notes.md"
    assert notes.is_file()

    replay_verifier = root / "scripts/verify_bag_topic_replay.sh"
    assert replay_verifier.is_file()
    assert os.access(replay_verifier, os.X_OK)
