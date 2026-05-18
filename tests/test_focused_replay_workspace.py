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


def test_git_ignores_local_replay_agent_outputs_without_hiding_source_paths():
    root = _workspace_root()

    ignored_paths = [
        Path(".ros/f040-replay.log"),
        Path(".ros/log/f040-node.log"),
        Path(".codex/auth.json"),
        Path(".codex/log/f040-codex.log"),
        Path(".home/.bash_history"),
        Path(".harness/runs/f040/output.log"),
        Path(".harness/HALT.local"),
        Path(".harness/local_state.json"),
        Path(".harness/state/runtime.json"),
        Path("catkin_ws/build/f040/generated.o"),
        Path("catkin_ws/devel/f040/setup.sh"),
        Path("catkin_ws/install/f040/manifest.txt"),
        Path("catkin_ws/logs/f040/build.log"),
        Path("catkin_ws/.catkin_tools/f040.yaml"),
        Path("catkin_ws/src/ros_opentelemetry_examples/msg_gen/generated.py"),
        Path("catkin_ws/src/ros_opentelemetry_examples/srv_gen/generated.py"),
        Path("catkin_ws/src/ros_opentelemetry_examples/action_gen/generated.py"),
        Path("catkin_ws/src/ros_opentelemetry_examples/cmake-build-debug/cache.txt"),
        Path("tests/__pycache__/f040.pyc"),
        Path(".pytest_cache/v/cache/nodeids"),
        Path(".mypy_cache/f040/meta.json"),
        Path(".cache/f040/tool.json"),
        Path("logs/f040.log"),
        Path("tmp/f040.tmp"),
        Path(".env"),
        Path(".env.local"),
        Path("credentials.json"),
        Path("openai_api_key.txt"),
        Path("secret.pem"),
    ]
    trackable_paths = [
        Path("catkin_ws/src/ros_opentelemetry_examples/scripts/f040_replay.py"),
        Path("docs/f040.md"),
        Path("observability/f040.yml"),
        Path("scripts/f040_check.sh"),
        Path(".harness/feature_list.json"),
        Path("tests/f040_test.py"),
    ]

    created_files = []
    try:
        for relative_path in ignored_paths:
            path = root / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_text("f040 local artifact\n", encoding="utf-8")
                created_files.append(path)

        status_result = subprocess.run(
            ["git", "status", "--ignored", "--short"],
            cwd=str(root),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
            check=True,
        )
        ignored_status = {
            line[3:] for line in status_result.stdout.splitlines() if line.startswith("!! ")
        }
        for relative_path in ignored_paths:
            path = str(relative_path)
            assert any(
                ignored == path or path.startswith(ignored.rstrip("/") + "/")
                for ignored in ignored_status
            ), f"{relative_path} should appear as ignored in git status"

        for relative_path in trackable_paths:
            check_result = subprocess.run(
                ["git", "check-ignore", "--quiet", str(relative_path)],
                cwd=str(root),
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=10,
            )
            assert check_result.returncode == 1, f"{relative_path} should remain trackable"

        staged_result = subprocess.run(
            ["git", "diff", "--cached", "--name-only"],
            cwd=str(root),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
            check=True,
        )
        staged_credentials = [
            path
            for path in staged_result.stdout.splitlines()
            if any(secret in path.lower() for secret in ("credential", "secret", "auth", "api_key"))
        ]
        assert staged_credentials == []
    finally:
        for path in reversed(created_files):
            path.unlink(missing_ok=True)
