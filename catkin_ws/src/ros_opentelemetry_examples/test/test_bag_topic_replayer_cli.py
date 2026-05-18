import base64
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from urllib import request

from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import (
    ExportMetricsServiceRequest,
)


def _workspace_root() -> Path:
    path = Path(__file__).resolve()
    for parent in path.parents:
        if (parent / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag").exists():
            return parent
    raise AssertionError("workspace root not found")


def test_init_check_is_fast_smoke_check_and_init_delegates_replay_verification():
    root = _workspace_root()

    start = time.monotonic()
    check_result = subprocess.run(
        [str(root / "init.sh"), "--check"],
        cwd=str(root),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=10,
    )
    elapsed = time.monotonic() - start

    assert check_result.returncode == 0, check_result.stderr + check_result.stdout
    assert elapsed < 10.0
    assert "workspace structure OK" in check_result.stdout

    scratch_dir = root / ".ros"
    scratch_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(scratch_dir)) as temp_dir:
        temp_root = Path(temp_dir)
        (temp_root / ".harness").mkdir()
        (temp_root / "catkin_ws/src").mkdir(parents=True)
        (temp_root / "tests").mkdir()
        (temp_root / "scripts").mkdir()
        call_log = temp_root / "calls.log"
        init_copy = temp_root / "init.sh"
        init_copy.write_text((root / "init.sh").read_text(encoding="utf-8"), encoding="utf-8")
        init_copy.chmod(0o755)
        (temp_root / "scripts/dev_check.sh").write_text(
            f"#!/usr/bin/env bash\necho dev_check_called >> {call_log}\nexit 23\n",
            encoding="utf-8",
        )
        (temp_root / "scripts/dev_check.sh").chmod(0o755)
        (temp_root / "scripts/verify_bag_topic_replay.sh").write_text(
            f"#!/usr/bin/env bash\necho replay_verifier_called >> {call_log}\n",
            encoding="utf-8",
        )
        (temp_root / "scripts/verify_bag_topic_replay.sh").chmod(0o755)

        smoke_result = subprocess.run(
            ["bash", str(init_copy), "--check"],
            cwd=str(temp_root),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
        )
        assert smoke_result.returncode == 0, smoke_result.stderr + smoke_result.stdout
        assert not call_log.exists()

        full_result = subprocess.run(
            ["bash", str(init_copy)],
            cwd=str(temp_root),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
        )
        calls = call_log.read_text(encoding="utf-8")

        assert full_result.returncode == 0, full_result.stderr + full_result.stdout
        assert "replay_verifier_called" in calls
        assert "dev_check_called" not in calls


def test_collector_accepts_and_routes_replay_otlp_signals_and_json_logs():
    import yaml

    root = _workspace_root()
    collector_config = root / "observability/otel-collector.yaml"

    with collector_config.open(encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file)

    otlp_protocols = config["receivers"]["otlp"]["protocols"]
    assert otlp_protocols["grpc"]["endpoint"] == "0.0.0.0:4317"
    assert otlp_protocols["http"]["endpoint"] == "0.0.0.0:4318"

    replay_log_receiver = config["receivers"]["filelog/ros"]
    assert "/workspace/ros1-otel/.ros/log/**/*.log" in replay_log_receiver["include"]
    json_log_parser = next(
        (
            operator
            for operator in replay_log_receiver["operators"]
            if operator["type"] == "json_parser"
        ),
        None,
    )
    assert json_log_parser is not None
    assert json_log_parser["parse_from"] == "body"

    pipelines = config["service"]["pipelines"]
    assert pipelines["traces"]["receivers"] == ["otlp"]
    assert "otlp/jaeger" in pipelines["traces"]["exporters"]
    assert pipelines["metrics"]["receivers"] == ["otlp"]
    assert "prometheus" in pipelines["metrics"]["exporters"]
    assert set(pipelines["logs"]["receivers"]) == {"otlp", "filelog/ros"}
    assert "otlphttp/loki" in pipelines["logs"]["exporters"]

    assert config["exporters"]["otlp/jaeger"]["endpoint"] == "jaeger:4317"
    assert config["exporters"]["prometheus"]["endpoint"] == "0.0.0.0:9464"
    assert config["exporters"]["otlphttp/loki"]["endpoint"] == "http://loki:3100/otlp"


class _JaegerLikeOtlpEndpoint:
    def __init__(self):
        self._spans = []
        self._logs = []
        self._metrics = []
        endpoint = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                if self.path.endswith("/v1/traces"):
                    export = ExportTraceServiceRequest()
                    export.ParseFromString(body)
                    endpoint._record_trace_export(export)
                if self.path.endswith("/v1/metrics"):
                    export = ExportMetricsServiceRequest()
                    export.ParseFromString(body)
                    endpoint._record_metric_export(export)
                if self.path.endswith("/v1/logs"):
                    endpoint._record_log_export(json.loads(body.decode("utf-8")))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

            def do_GET(self):
                if self.path.startswith("/loki/api/v1/query_range"):
                    parsed = urlparse(self.path)
                    query = parse_qs(parsed.query).get("query", [""])[0]
                    logs = endpoint._logs
                    if "trace_id=" in query:
                        trace_id = query.split("trace_id=", 1)[1].split()[0].strip('"{}')
                        logs = [
                            log
                            for log in endpoint._logs
                            if log.get("trace_id") == trace_id
                            or log.get("traceId") == trace_id
                        ]
                    values = [
                        [str(index + 1), json.dumps(log, sort_keys=True)]
                        for index, log in enumerate(logs)
                    ]
                    payload = {
                        "status": "success",
                        "data": {
                            "resultType": "streams",
                            "result": [{"stream": {}, "values": values}] if values else [],
                        },
                    }
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps(payload).encode("utf-8"))
                    return
                if self.path.startswith("/api/v1/query"):
                    parsed = urlparse(self.path)
                    query = parse_qs(parsed.query).get("query", [""])[0]
                    results = endpoint._prometheus_results(query)
                    payload = {
                        "status": "success",
                        "data": {
                            "resultType": "vector",
                            "result": results,
                        },
                    }
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps(payload).encode("utf-8"))
                    return
                if not self.path.startswith("/api/traces/"):
                    self.send_error(404)
                    return
                trace_id = self.path.rsplit("/", 1)[-1]
                spans = [
                    span for span in endpoint._spans if span["traceID"] == trace_id
                ]
                payload = {"data": [{"traceID": trace_id, "spans": spans}]}
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode("utf-8"))

            def log_message(self, _format, *_args):
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(target=self._server.serve_forever)
        self._thread.daemon = True

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, traceback):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)
        return False

    def _record_trace_export(self, export):
        for resource_spans in export.resource_spans:
            for scope_spans in resource_spans.scope_spans:
                for span in scope_spans.spans:
                    trace_id = span.trace_id.hex()
                    parent_span_id = span.parent_span_id.hex()
                    references = []
                    if parent_span_id:
                        references.append(
                            {
                                "refType": "CHILD_OF",
                                "traceID": trace_id,
                                "spanID": parent_span_id,
                            }
                        )
                    self._spans.append(
                        {
                            "traceID": trace_id,
                            "spanID": span.span_id.hex(),
                            "operationName": span.name,
                            "references": references,
                            "tags": [
                                {
                                    "key": attribute.key,
                                    "value": _attribute_value(attribute.value),
                                }
                                for attribute in span.attributes
                            ],
                        }
                    )

    def _record_log_export(self, export):
        for resource_log in export.get("resourceLogs", []):
            for scope_log in resource_log.get("scopeLogs", []):
                for log_record in scope_log.get("logRecords", []):
                    body = log_record.get("body", {})
                    line = body.get("stringValue", "")
                    try:
                        parsed_line = json.loads(line)
                    except json.JSONDecodeError:
                        parsed_line = {"message": line}
                    if "traceId" in log_record:
                        parsed_line["traceId"] = log_record["traceId"]
                    if "spanId" in log_record:
                        parsed_line["spanId"] = log_record["spanId"]
                    self._logs.append(parsed_line)

    def _record_metric_export(self, export):
        for resource_metric in export.resource_metrics:
            for scope_metric in resource_metric.scope_metrics:
                for metric in scope_metric.metrics:
                    data = metric.WhichOneof("data")
                    if data == "sum":
                        data_points = metric.sum.data_points
                    elif data == "gauge":
                        data_points = metric.gauge.data_points
                    else:
                        continue
                    for point in data_points:
                        self._metrics.append(
                            {
                                "name": metric.name,
                                "labels": {
                                    attribute.key: _attribute_value(attribute.value)
                                    for attribute in point.attributes
                                },
                                "value": point.as_int
                                if point.HasField("as_int")
                                else point.as_double,
                            }
                        )

    def _prometheus_results(self, query):
        metric_name = query.split("{", 1)[0]
        match_labels = {}
        if "{" in query and "}" in query:
            label_filter = query.split("{", 1)[1].split("}", 1)[0]
            for item in label_filter.split(","):
                if not item or "=" not in item:
                    continue
                key, value = item.split("=", 1)
                match_labels[key.strip()] = value.strip().strip('"')
        latest_by_series = {}
        for metric in self._metrics:
            exported_names = {
                metric["name"],
                f"{metric['name']}_total",
                f"ros1_otel_{metric['name']}",
                f"ros1_otel_{metric['name']}_total",
            }
            if metric_name not in exported_names:
                continue
            if any(
                str(metric["labels"].get(key)) != value
                for key, value in match_labels.items()
            ):
                continue
            series_key = tuple(sorted(metric["labels"].items()))
            latest_by_series[series_key] = (
                {
                    "__name__": metric_name,
                    **metric["labels"],
                },
                metric["value"],
            )
        return [
            {"metric": labels, "value": [1, str(value)]}
            for labels, value in latest_by_series.values()
        ]

    def trace(self, trace_id):
        with request.urlopen(f"{self.url}/api/traces/{trace_id}", timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))

    def loki_query(self, trace_id):
        query = request.quote(f'{{service_name="ros1_otel_bag_replayer"}} trace_id="{trace_id}"')
        with request.urlopen(
            f"{self.url}/loki/api/v1/query_range?query={query}", timeout=5
        ) as response:
            return json.loads(response.read().decode("utf-8"))

    def prometheus_query(self, query):
        encoded_query = request.quote(query)
        with request.urlopen(
            f"{self.url}/api/v1/query?query={encoded_query}", timeout=5
        ) as response:
            return json.loads(response.read().decode("utf-8"))


class _ReplayVerificationStack:
    def __init__(
        self,
        root,
        jaeger_traces_available=True,
        loki_logs_available=True,
        prometheus_replay_metrics_available=True,
        success_failure_metric_initially_missing=False,
    ):
        self.root = Path(root)
        self.jaeger_traces_available = jaeger_traces_available
        self.loki_logs_available = loki_logs_available
        self.prometheus_replay_metrics_available = prometheus_replay_metrics_available
        self.success_failure_metric_initially_missing = (
            success_failure_metric_initially_missing
        )
        self.grafana_proxy_paths = []
        self.grafana_dashboard_paths = []
        self.prometheus_queries = []
        self.loki_queries = []
        self.jaeger_queries = []
        self._success_failure_queries = 0
        self._missing_failure_queries = 0
        stack = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.startswith("/api/datasources/proxy/uid/"):
                    stack.grafana_proxy_paths.append(self.path)
                    proxied_path = self.path.split("/api/datasources/proxy/uid/", 1)[1]
                    _uid, proxied_path = proxied_path.split("/", 1)
                    self.path = "/" + proxied_path

                if self.path == "/api/health":
                    self._json({"database": "ok"})
                    return
                if self.path.startswith("/api/dashboards/uid/"):
                    self._json(stack._grafana_dashboard_payload(self.path))
                    return
                if self.path in {"/-/ready", "/ready"}:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"ready")
                    return
                if self.path.startswith("/api/services"):
                    self._json({"data": ["ros1_otel_bag_replayer"]})
                    return
                if self.path.startswith("/api/v1/query"):
                    parsed = urlparse(self.path)
                    query = parse_qs(parsed.query).get("query", [""])[0]
                    stack.prometheus_queries.append(query)
                    self._json(stack._prometheus_payload(query))
                    return
                if self.path.startswith("/loki/api/v1/query_range"):
                    parsed = urlparse(self.path)
                    query = parse_qs(parsed.query).get("query", [""])[0]
                    stack.loki_queries.append(query)
                    result = (
                        [{"stream": {}, "values": [["1", "{}"]]}]
                        if stack.loki_logs_available
                        else []
                    )
                    self._json(
                        {
                            "status": "success",
                            "data": {
                                "resultType": "streams",
                                "result": result,
                            },
                        }
                    )
                    return
                if self.path.startswith("/api/traces"):
                    self._json(stack._jaeger_payload(self.path))
                    return
                self.send_error(404)

            def _json(self, payload):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode("utf-8"))

            def log_message(self, _format, *_args):
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(target=self._server.serve_forever)
        self._thread.daemon = True

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, traceback):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)
        return False

    def _manifest(self):
        manifest = self.root / ".ros/bag-replay-status_base_status-latest.json"
        if not manifest.exists():
            return {"root_trace_id": "0" * 32, "message_count": 10}
        with manifest.open(encoding="utf-8") as manifest_file:
            return json.load(manifest_file)

    def _grafana_dashboard_payload(self, path):
        self.grafana_dashboard_paths.append(path)
        dashboard_path = (
            self.root / "observability/grafana/dashboards/rosbag-replay.json"
        )
        with dashboard_path.open(encoding="utf-8") as dashboard_file:
            dashboard = json.load(dashboard_file)
        return {
            "dashboard": dashboard,
            "meta": {
                "url": f"/d/{dashboard['uid']}/rosbag-replay",
            },
        }

    def _prometheus_payload(self, query):
        def empty_result():
            return {
                "status": "success",
                "data": {
                    "resultType": "vector",
                    "result": [],
                },
            }

        value = "0"
        if "rosbag_replay_messages" in query:
            if not self.prometheus_replay_metrics_available:
                return empty_result()
            value = "10"
        elif "rosbag_replay_duration" in query:
            if not self.prometheus_replay_metrics_available:
                return empty_result()
            value = "1.5"
        elif "rosbag_replay_processing_latency" in query:
            if not self.prometheus_replay_metrics_available:
                return empty_result()
            value = "0.01"
        elif "rosbag_replay_failures" in query and "/status/not_base_status" in query:
            self._missing_failure_queries += 1
            value = "1" if self._missing_failure_queries > 1 else "0"
        elif "rosbag_replay_failures" in query:
            self._success_failure_queries += 1
            if (
                self.success_failure_metric_initially_missing
                and self._success_failure_queries == 1
            ):
                return {
                    "status": "success",
                    "data": {
                        "resultType": "vector",
                        "result": [],
                    },
                }
        else:
            return empty_result()

        return {
            "status": "success",
            "data": {
                "resultType": "vector",
                "result": [{"metric": {}, "value": [1, value]}],
            },
        }

    def _jaeger_payload(self, path):
        self.jaeger_queries.append(path)
        if not self.jaeger_traces_available:
            return {"data": []}
        manifest = self._manifest()
        trace_id = manifest["root_trace_id"]
        message_count = int(manifest["message_count"])
        spans = [
            {"traceID": trace_id, "spanID": f"{index + 1:016x}"}
            for index in range(message_count + 1)
        ]
        return {"data": [{"traceID": trace_id, "spans": spans}]}

    def prometheus_query(self, query):
        encoded_query = request.quote(query)
        with request.urlopen(
            f"{self.url}/api/v1/query?query={encoded_query}", timeout=5
        ) as response:
            return json.loads(response.read().decode("utf-8"))


def _run_documented_replay_verifier(
    root, stack, temp_path, jaeger_url=None, loki_url=None, prometheus_url=None
):
    return _run_documented_replay_verifier_command(
        root,
        stack,
        temp_path,
        str(root / "scripts/verify_bag_topic_replay.sh"),
        jaeger_url=jaeger_url,
        loki_url=loki_url,
        prometheus_url=prometheus_url,
    )


def _run_documented_replay_verifier_command(
    root, stack, temp_path, command, jaeger_url=None, loki_url=None, prometheus_url=None
):
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    bin_dir = temp_path / "bin"
    fake_catkin_ws = temp_path / "catkin_ws"
    bin_dir.mkdir()
    (fake_catkin_ws / "src").mkdir(parents=True)
    (fake_catkin_ws / "devel/bin").mkdir(parents=True)
    calls = temp_path / "rosrun-calls.log"

    (bin_dir / "catkin").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    (bin_dir / "catkin_test_results").write_text(
        "#!/usr/bin/env bash\nexit 0\n",
        encoding="utf-8",
    )
    (bin_dir / "roscore").write_text("#!/usr/bin/env bash\nsleep 60\n", encoding="utf-8")
    (bin_dir / "rosservice").write_text(
        "#!/usr/bin/env bash\nprintf '/rosout/get_loggers\\n/telemetry_echo\\n'\n",
        encoding="utf-8",
    )
    (bin_dir / "rostopic").write_text(
        (
            "#!/usr/bin/env bash\n"
            "printf '/telemetry_bag/status/base_status\\n"
            "/telemetry_topic\\n"
            "/telemetry_action/status\\n'\n"
        ),
        encoding="utf-8",
    )
    (bin_dir / "rosrun").write_text(
        f"""#!/usr/bin/env bash
set -euo pipefail
printf '%s\\n' "$*" >> "{calls}"
if [ "$2" = "bag_topic_subscriber" ]; then
  sleep 60
fi
if [ "$2" = "bag_topic_replayer.py" ]; then
  exec "{root}/catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py" "${{@:3}}"
fi
exit 1
""",
        encoding="utf-8",
    )
    for shim in bin_dir.iterdir():
        shim.chmod(0o755)
        (fake_catkin_ws / "devel/bin" / shim.name).symlink_to(shim)
    bash_env = temp_path / "bash-env.sh"
    bash_env.write_text(
        f"""catkin() {{ return 0; }}
catkin_test_results() {{ return 0; }}
rosservice() {{ printf '/rosout/get_loggers\\n/telemetry_echo\\n'; }}
rostopic() {{ printf '/telemetry_bag/status/base_status\\n/telemetry_topic\\n/telemetry_action/status\\n'; }}
roscore() {{ sleep 60; }}
rosrun() {{
  printf '%s\\n' "$*" >> "{calls}"
  if [ "$2" = "bag_topic_subscriber" ]; then
    sleep 60
  fi
  if [ "$2" = "bag_topic_replayer.py" ]; then
    "{root}/catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py" "${{@:3}}"
    return $?
  fi
  return 1
}}
setsid() {{ "$@"; }}
""",
        encoding="utf-8",
    )
    (fake_catkin_ws / "devel/setup.bash").write_text(
        f"export PATH={bin_dir}:{fake_catkin_ws / 'devel/bin'}:$PATH\n",
        encoding="utf-8",
    )

    env = os.environ.copy()
    env["BASH_ENV"] = str(bash_env)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    env["CATKIN_WS"] = str(fake_catkin_ws)
    env["BAG_PATH"] = str(bag)
    env["BAG_TOPIC"] = "/status/base_status"
    env["REPLAY_LIMIT"] = "10"
    env["JAEGER_URL"] = jaeger_url or stack.url
    env["PROMETHEUS_URL"] = prometheus_url or stack.url
    env["LOKI_URL"] = loki_url or stack.url
    env["GRAFANA_URL"] = stack.url
    env["ROS1_OTEL_ROOT"] = str(root)
    env["OTEL_SDK_DISABLED"] = "true"
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    result = subprocess.run(
        command,
        cwd=str(root),
        env=env,
        text=True,
        shell=True,
        executable="/bin/bash",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=45,
    )
    return result, calls


def _documented_replay_verification_command(root):
    readme = root / "README.md"
    lines = readme.read_text(encoding="utf-8").splitlines()
    in_section = False
    in_fence = False
    commands = []
    current = []

    for line in lines:
        if line.startswith("## "):
            in_section = line.strip() == "## Replay Verification"
            in_fence = False
            current = []
            continue
        if not in_section:
            continue
        if line.startswith("```"):
            if not in_fence:
                in_fence = line.strip() == "```bash"
                current = []
                continue
            command = "\n".join(current).strip()
            if "scripts/verify_bag_topic_replay.sh" in command:
                commands.append(command)
            in_fence = False
            current = []
            continue
        if in_fence:
            current.append(line)

    assert commands, "README.md must document one replay verification command"
    assert len(commands) == 1, commands
    return commands[0]


def test_readme_documents_one_command_for_replay_verification_loop():
    root = _workspace_root()

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(root) as stack:
        command = _documented_replay_verification_command(root)
        result, calls = _run_documented_replay_verifier_command(
            root, stack, Path(temp_dir), command
        )

        assert result.returncode == 0, result.stderr + result.stdout
        assert "Bag topic replay verified" in result.stdout
        assert "--limit 10" in calls.read_text(encoding="utf-8")
        assert any(
            "ros1_otel_rosbag_replay_messages_total" in query
            for query in stack.prometheus_queries
        )
        assert stack.loki_queries
        assert stack.jaeger_queries
        assert "/api/dashboards/uid/ros1-rosbag-replay" in stack.grafana_dashboard_paths


def test_runtime_verification_docs_do_not_route_to_obsolete_service_demo_flow():
    root = _workspace_root()
    docs = {
        "README.md": (root / "README.md").read_text(encoding="utf-8"),
        "docs/verification.md": (root / "docs/verification.md").read_text(
            encoding="utf-8"
        ),
        "docs/runs/baseline-otel-slice.md": (
            root / "docs/runs/baseline-otel-slice.md"
        ).read_text(encoding="utf-8"),
    }

    obsolete_runtime_terms = (
        "scripts/verify_telemetry_slice.sh",
        "ros1_otel_service_client",
        "ros1_otel_service_server",
        "ros1_otel_action_client",
        "ros1_otel_action_server",
        "bag_topic_subscriber",
        "topic_subscriber",
        "topic_publisher.py",
        "ros_service_requests_total",
        "ros_service_latency_seconds",
        "ros_action_goals_total",
        "ros_action_latency_seconds",
        "ros_action_status",
        "ros_topic_messages_total",
        "ros_topic_latency_seconds",
        "/telemetry_echo",
        "/telemetry_action",
        "/telemetry_topic",
    )

    for path, text in docs.items():
        assert "scripts/verify_bag_topic_replay.sh" in text, path
        for term in obsolete_runtime_terms:
            assert term not in text, f"{path} still documents obsolete {term}"


def test_default_development_check_runs_bounded_rosbag_replay_verification():
    root = _workspace_root()

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(root) as stack:
        result, calls = _run_documented_replay_verifier_command(
            root,
            stack,
            Path(temp_dir),
            str(root / "scripts/dev_check.sh"),
        )

        assert result.returncode == 0, result.stderr + result.stdout
        assert "Bag topic replay verified" in result.stdout
        assert "dev_check: all checks passed" in result.stdout

        rosrun_calls = calls.read_text(encoding="utf-8")
        assert "bag_topic_replayer.py" in rosrun_calls
        assert "--limit 10" in rosrun_calls
        invoked_nodes = {
            call.split()[1]
            for call in rosrun_calls.splitlines()
            if call.startswith("ros_opentelemetry_examples ")
        }
        for obsolete_demo in (
            "bag_topic_subscriber",
            "service_server",
            "service_client.py",
            "topic_subscriber",
            "topic_publisher.py",
            "action_server",
            "action_client.py",
        ):
            assert obsolete_demo not in invoked_nodes

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(root) as stack:
        stack.prometheus_replay_metrics_available = False
        failed_result, _calls = _run_documented_replay_verifier_command(
            root,
            stack,
            Path(temp_dir),
            str(root / "scripts/dev_check.sh"),
        )

        assert failed_result.returncode != 0
        assert "telemetry verification failed" in failed_result.stderr
        assert "verify_bag_topic_replay" in failed_result.stderr
        assert "ros1_otel_rosbag_replay_messages_total" in failed_result.stderr


def test_documented_replay_verifier_queries_all_backends_for_bounded_replay():
    root = _workspace_root()
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(root) as stack:
        result, calls = _run_documented_replay_verifier(root, stack, Path(temp_dir))

        assert result.returncode == 0, result.stderr + result.stdout
        assert "Bag topic replay verified" in result.stdout

        rosrun_calls = calls.read_text(encoding="utf-8")
        assert f"--bag {bag}" in rosrun_calls
        assert "--topic /status/base_status" in rosrun_calls
        assert "--limit 10" in rosrun_calls
        assert "/api/datasources/proxy/uid/Prometheus/" in "\n".join(
            stack.grafana_proxy_paths
        )
        assert "/api/datasources/proxy/uid/Loki/" in "\n".join(
            stack.grafana_proxy_paths
        )
        assert "/api/datasources/proxy/uid/Jaeger/" in "\n".join(
            stack.grafana_proxy_paths
        )
        assert "/api/dashboards/uid/ros1-rosbag-replay" in stack.grafana_dashboard_paths


def test_replay_verifier_requires_only_focused_rosbag_replay_metric_names():
    root = _workspace_root()

    focused_replay_metrics = {
        "ros1_otel_rosbag_replay_messages_total",
        "ros1_otel_rosbag_replay_failures_total",
        "ros1_otel_rosbag_replay_duration_seconds",
        "ros1_otel_rosbag_replay_processing_latency_seconds",
    }
    obsolete_metric_names = {
        "ros1_otel_ros_service_requests_total",
        "ros1_otel_ros_service_latency_seconds",
        "ros1_otel_ros_topic_messages_total",
        "ros1_otel_ros_topic_latency_seconds",
        "ros1_otel_ros_action_goals_total",
        "ros1_otel_ros_action_latency_seconds",
        "ros1_otel_ros_action_status",
    }

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(root) as stack:
        result, _calls = _run_documented_replay_verifier(root, stack, Path(temp_dir))

        assert result.returncode == 0, result.stderr + result.stdout
        queried_metric_names = {
            query.split("{", 1)[0] for query in stack.prometheus_queries
        }
        assert focused_replay_metrics <= queried_metric_names
        assert obsolete_metric_names.isdisjoint(queried_metric_names)

        for metric_name in obsolete_metric_names:
            response = stack.prometheus_query(metric_name)
            assert response["data"]["result"] == []


def test_replay_verifier_does_not_start_legacy_topic_or_action_demo_nodes():
    root = _workspace_root()

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(root) as stack:
        result, calls = _run_documented_replay_verifier(root, stack, Path(temp_dir))

        assert result.returncode == 0, result.stderr + result.stdout
        invoked_nodes = {
            call.split()[1]
            for call in calls.read_text(encoding="utf-8").splitlines()
            if call.startswith("ros_opentelemetry_examples ")
        }
        assert "bag_topic_replayer.py" in invoked_nodes
        for obsolete_demo in (
            "bag_topic_subscriber",
            "topic_subscriber",
            "topic_publisher.py",
            "action_server",
            "action_client.py",
        ):
            assert obsolete_demo not in invoked_nodes


def test_replay_verifier_allows_initially_absent_zero_success_failure_metric():
    root = _workspace_root()

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(
        root, success_failure_metric_initially_missing=True
    ) as stack:
        result, _calls = _run_documented_replay_verifier(root, stack, Path(temp_dir))

        assert result.returncode == 0, result.stderr + result.stdout
        assert "Bag topic replay verified" in result.stdout


def test_replay_verifier_fails_when_jaeger_replay_trace_evidence_is_missing():
    root = _workspace_root()

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(
        root, jaeger_traces_available=False
    ) as stack:
        result, _calls = _run_documented_replay_verifier(root, stack, Path(temp_dir))

        assert result.returncode != 0
        assert "missing Jaeger replay trace evidence" in result.stderr
        assert stack.jaeger_queries


def test_replay_verifier_names_missing_jaeger_replay_trace_evidence_when_jaeger_url_is_unreachable():
    root = _workspace_root()

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(root) as stack:
        result, _calls = _run_documented_replay_verifier(
            root,
            stack,
            Path(temp_dir),
            jaeger_url="http://127.0.0.1:9",
        )

        assert result.returncode != 0
        assert "missing Jaeger replay trace evidence" in result.stderr


def test_replay_verifier_fails_when_loki_correlated_log_evidence_is_missing():
    root = _workspace_root()

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(
        root, loki_logs_available=False
    ) as stack:
        result, _calls = _run_documented_replay_verifier(root, stack, Path(temp_dir))

        assert result.returncode != 0
        assert "missing Loki trace/span log evidence" in result.stderr
        assert stack.loki_queries


def test_replay_verifier_names_missing_loki_trace_span_log_evidence_when_loki_url_is_unreachable():
    root = _workspace_root()

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(root) as stack:
        result, _calls = _run_documented_replay_verifier(
            root,
            stack,
            Path(temp_dir),
            loki_url="http://127.0.0.1:9",
        )

        assert result.returncode != 0
        assert "missing Loki trace/span log evidence" in result.stderr


def test_replay_verifier_fails_when_prometheus_replay_metrics_are_missing():
    root = _workspace_root()

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(
        root, prometheus_replay_metrics_available=False
    ) as stack:
        result, _calls = _run_documented_replay_verifier(root, stack, Path(temp_dir))

        assert result.returncode != 0
        assert (
            "missing Prometheus replay metric ros1_otel_rosbag_replay_messages_total"
            in result.stderr
        )
        assert any(
            "ros1_otel_rosbag_replay_messages_total" in query
            for query in stack.prometheus_queries
        )


def test_replay_verifier_names_missing_prometheus_replay_metric_when_prometheus_url_is_unreachable():
    root = _workspace_root()

    with tempfile.TemporaryDirectory() as temp_dir, _ReplayVerificationStack(root) as stack:
        result, _calls = _run_documented_replay_verifier(
            root,
            stack,
            Path(temp_dir),
            prometheus_url="http://127.0.0.1:9",
        )

        assert result.returncode != 0
        assert (
            "missing Prometheus replay metric ros1_otel_rosbag_replay_messages_total"
            in result.stderr
        )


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
        manifest_log = json.loads(result.stdout.strip().splitlines()[-1])
        assert manifest_log["event"] == "replay-manifest-written"
        assert manifest_log["manifest_path"] == str(manifest)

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


def test_bag_topic_replayer_accepts_cli_and_env_replay_configuration():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["OTEL_SDK_DISABLED"] = "true"

    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)
        cli_manifest = temp_path / "cli-config.json"
        env_manifest = temp_path / "env-config.json"
        requested_topic = "/status/cloud_connection"

        cli_result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--topic",
                requested_topic,
                "--limit",
                "2",
                "--no-preserve-timing",
                "--otlp-endpoint",
                "http://collector-cli:4318",
                "--otlp-traces-endpoint",
                "http://collector-cli:4318/custom/traces",
                "--otlp-metrics-endpoint",
                "http://collector-cli:4318/custom/metrics",
                "--otlp-logs-endpoint",
                "http://collector-cli:4318/custom/logs",
                "--manifest",
                str(cli_manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
        )

        assert cli_result.returncode == 0, cli_result.stderr + cli_result.stdout

        env_run = env.copy()
        env_run["BAG_PATH"] = str(bag)
        env_run["BAG_TOPIC"] = requested_topic
        env_run["REPLAY_LIMIT"] = "3"
        env_run["OTEL_EXPORTER_OTLP_ENDPOINT"] = "http://collector-env:4318"
        env_run["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = (
            "http://collector-env:4318/custom/traces"
        )
        env_run["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = (
            "http://collector-env:4318/custom/metrics"
        )
        env_run["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = (
            "http://collector-env:4318/custom/logs"
        )

        env_result = subprocess.run(
            [
                str(replayer),
                "--no-preserve-timing",
                "--manifest",
                str(env_manifest),
            ],
            cwd=str(root),
            env=env_run,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
        )

        assert env_result.returncode == 0, env_result.stderr + env_result.stdout

        with cli_manifest.open(encoding="utf-8") as manifest_file:
            cli_replay = json.load(manifest_file)
        with env_manifest.open(encoding="utf-8") as manifest_file:
            env_replay = json.load(manifest_file)

        assert cli_replay["bag_path"] == str(bag.resolve())
        assert cli_replay["original_topic"] == requested_topic
        assert cli_replay["base_status_topic"] == requested_topic
        assert cli_replay["message_count"] == 2
        assert cli_replay["replay_mode"] == "first_2"
        assert cli_replay["telemetry_setup"]["otlp_endpoint"] == (
            "http://collector-cli:4318"
        )
        assert cli_replay["telemetry_setup"]["otlp_traces_endpoint"] == (
            "http://collector-cli:4318/custom/traces"
        )
        assert cli_replay["telemetry_setup"]["otlp_metrics_endpoint"] == (
            "http://collector-cli:4318/custom/metrics"
        )
        assert cli_replay["telemetry_setup"]["otlp_logs_endpoint"] == (
            "http://collector-cli:4318/custom/logs"
        )

        assert env_replay["bag_path"] == str(bag.resolve())
        assert env_replay["original_topic"] == requested_topic
        assert env_replay["base_status_topic"] == requested_topic
        assert env_replay["message_count"] == 3
        assert env_replay["replay_mode"] == "first_3"
        assert env_replay["telemetry_setup"]["otlp_endpoint"] == (
            "http://collector-env:4318"
        )
        assert env_replay["telemetry_setup"]["otlp_traces_endpoint"] == (
            "http://collector-env:4318/custom/traces"
        )
        assert env_replay["telemetry_setup"]["otlp_metrics_endpoint"] == (
            "http://collector-env:4318/custom/metrics"
        )
        assert env_replay["telemetry_setup"]["otlp_logs_endpoint"] == (
            "http://collector-env:4318/custom/logs"
        )


def test_bag_topic_replayer_fails_fast_when_collector_exporter_path_is_unreachable():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["ROS1_OTEL_EXPORTER_TIMEOUT_SECONDS"] = "0.25"
    env.pop("OTEL_SDK_DISABLED", None)
    for name in (
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
        "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT",
        "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT",
    ):
        env.pop(name, None)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        start = time.monotonic()
        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "1",
                "--no-preserve-timing",
                "--otlp-endpoint",
                "http://127.0.0.1:9",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=8,
        )
        elapsed = time.monotonic() - start

        assert result.returncode != 0
        assert elapsed < 3.0
        assert "Telemetry Replay requires the OpenTelemetry Collector" in result.stderr
        assert "unreachable exporter path" in result.stderr
        assert "http://127.0.0.1:9/v1/traces" in result.stderr
        assert "Traceback" not in result.stderr
        assert not manifest.exists()


def test_bag_manifest_checker_cross_checks_replay_manifest_against_source_rosbag():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    checker = root / "scripts/check_bag_manifest.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["OTEL_SDK_DISABLED"] = "true"

    with tempfile.TemporaryDirectory() as temp_dir:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"

        replay_result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--topic",
                "/status/base_status",
                "--limit",
                "3",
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

        assert replay_result.returncode == 0, replay_result.stderr + replay_result.stdout
        manifest_log = json.loads(replay_result.stdout.strip().splitlines()[-1])
        assert manifest_log["event"] == "replay-manifest-written"
        assert manifest_log["manifest_path"] == str(manifest)

        check_result = subprocess.run(
            [sys.executable, str(checker), str(manifest)],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
        )
        assert check_result.returncode == 0, check_result.stderr + check_result.stdout

        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        tamper_cases = {
            "message_count": lambda tampered: tampered.update({"message_count": 2}),
            "sequence": lambda tampered: tampered["messages"][1].update({"sequence": 99}),
            "bag_timestamp": lambda tampered: tampered["messages"][1].update(
                {"bag_timestamp": tampered["messages"][1]["bag_timestamp"] + 1.0}
            ),
            "message_type": lambda tampered: tampered["messages"][1].update(
                {"message_type": "tampered_msgs/Status"}
            ),
            "payload_hash": lambda tampered: tampered["messages"][1].update(
                {"payload_hash": "0" * 64}
            ),
        }

        for field_name, tamper in tamper_cases.items():
            tampered_manifest = json.loads(json.dumps(replay_manifest))
            tamper(tampered_manifest)
            tampered_path = Path(temp_dir) / f"tampered-{field_name}.json"
            with tampered_path.open("w", encoding="utf-8") as manifest_file:
                json.dump(tampered_manifest, manifest_file)

            tampered_result = subprocess.run(
                [sys.executable, str(checker), str(tampered_path)],
                cwd=str(root),
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=15,
            )

            assert tampered_result.returncode != 0, field_name


def test_bag_topic_replayer_validates_bag_path_before_telemetry_output():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["OTEL_SDK_DISABLED"] = "true"

    with tempfile.TemporaryDirectory() as temp_dir:
        missing_bag = Path(temp_dir) / "missing-base-status.bag"
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(missing_bag),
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

        assert result.returncode != 0
        assert str(missing_bag) in result.stderr
        assert "Traceback" not in result.stderr
        assert result.stdout == ""
        assert not manifest.exists()

        success_result = subprocess.run(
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

        assert success_result.returncode == 0, success_result.stderr + success_result.stdout
        assert manifest.exists()


def test_bag_topic_replayer_validates_configured_base_status_topic_before_processing():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["OTEL_SDK_DISABLED"] = "true"

    with tempfile.TemporaryDirectory() as temp_dir:
        valid_manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        valid_result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--topic",
                "/status/base_status",
                "--manifest",
                str(valid_manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
        )

        assert valid_result.returncode == 0, valid_result.stderr + valid_result.stdout
        assert "Bag topic message processed" in valid_result.stdout
        assert valid_manifest.exists()

        missing_topic = "/status/does_not_exist"
        missing_manifest = Path(temp_dir) / "bag-replay-missing-topic.json"
        missing_result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--topic",
                missing_topic,
                "--manifest",
                str(missing_manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
        )

        assert missing_result.returncode != 0
        assert "configured base status topic" in missing_result.stderr
        assert missing_topic in missing_result.stderr
        assert "Traceback" not in missing_result.stderr
        assert missing_result.stdout == ""
        assert not missing_manifest.exists()


def test_bag_topic_replayer_does_not_fallback_to_misspelled_base_status_topic():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["OTEL_SDK_DISABLED"] = "true"

    with tempfile.TemporaryDirectory() as temp_dir:
        fake_modules = Path(temp_dir) / "fake_modules"
        fake_modules.mkdir()
        (fake_modules / "rosbag.py").write_text(
            """
class Bag:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def get_type_and_topic_info(self):
        return None, {"/staus/base_status": object()}

    def read_messages(self, topics=None, raw=False):
        raise AssertionError("replayer must not read misspelled fallback topic")
""",
            encoding="utf-8",
        )
        bag = Path(temp_dir) / "typo-only-base-status.bag"
        bag.write_bytes(b"not a real bag; fake rosbag module supplies topic listing")
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["PYTHONPATH"] = (
            str(fake_modules)
            + os.pathsep
            + env.get("PYTHONPATH", "")
        )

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

        assert result.returncode != 0
        assert "configured base status topic" in result.stderr
        assert "/status/base_status" in result.stderr
        assert "/staus/base_status" not in result.stderr
        assert result.stdout == ""
        assert "Traceback" not in result.stderr
        assert not manifest.exists()


def test_bounded_replay_processes_requested_base_status_message_count():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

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
                "--limit",
                "4",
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
        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        assert replay_manifest["original_topic"] == "/status/base_status"
        assert replay_manifest["message_count"] == 4
        assert len(replay_manifest["messages"]) == 4
        stdout_logs = [json.loads(line) for line in result.stdout.splitlines()]
        message_logs = [
            line for line in stdout_logs if line["event"] == "message-replayed"
        ]
        assert len(message_logs) == 4
        assert [line["sequence"] for line in message_logs] == [0, 1, 2, 3]
        assert {line["payload_hash"] for line in message_logs} == {
            message["payload_hash"] for message in replay_manifest["messages"]
        }


def test_replay_telemetry_is_self_contained_in_replayer_package():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)

    with tempfile.TemporaryDirectory() as temp_dir, _JaegerLikeOtlpEndpoint() as telemetry:
        fake_modules = Path(temp_dir) / "fake_modules"
        fake_modules.mkdir()
        (fake_modules / "rosbag.py").write_text(
            """
class _Stamp:
    def __init__(self, stamp):
        self.secs = int(stamp)
        self.nsecs = int(round((stamp - self.secs) * 1000000000))

class Bag:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def get_type_and_topic_info(self):
        return None, {"/status/base_status": object()}

    def read_messages(self, topics=None, raw=False):
        for index, payload in enumerate([b"first", b"second"]):
            yield (
                "/status/base_status",
                ("exr_msgs/MobileBaseStatus", payload, "fake-md5"),
                _Stamp(10.0 + index),
            )
""",
            encoding="utf-8",
        )
        bag = Path(temp_dir) / "self-contained-replay.bag"
        bag.write_bytes(b"fake bag; rosbag module supplies messages")
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["PYTHONPATH"] = str(fake_modules)
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = telemetry.url
        env["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"{telemetry.url}/v1/traces"
        env["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = f"{telemetry.url}/v1/metrics"
        env["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = f"{telemetry.url}/v1/logs"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "2",
                "--no-preserve-timing",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )

        assert result.returncode == 0, result.stderr + result.stdout
        assert "ros_opentelemetry_py" not in replayer.read_text(encoding="utf-8")

        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        trace = telemetry.trace(replay_manifest["root_trace_id"])
        response = telemetry.loki_query(replay_manifest["root_trace_id"])
        messages_query = replay_manifest["backend_query_hints"]["prometheus"][
            "messages_total"
        ]
        latency_query = replay_manifest["backend_query_hints"]["prometheus"][
            "processing_latency_seconds"
        ]

        assert replay_manifest["message_count"] == 2
        assert replay_manifest["replay_status"] == "success"
        assert len(trace["data"][0]["spans"]) >= 3
        assert response["data"]["result"]
        assert telemetry.prometheus_query(messages_query)["data"]["result"]
        assert telemetry.prometheus_query(latency_query)["data"]["result"]


def test_bounded_replay_preserves_original_timing_by_default():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["OTEL_SDK_DISABLED"] = "true"
    env["PYTHONUNBUFFERED"] = "1"

    with tempfile.TemporaryDirectory() as temp_dir:
        fake_modules = Path(temp_dir) / "fake_modules"
        fake_modules.mkdir()
        (fake_modules / "rosbag.py").write_text(
            """
class _Stamp:
    def __init__(self, stamp):
        self.secs = int(stamp)
        self.nsecs = int(round((stamp - self.secs) * 1000000000))

class Bag:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def get_type_and_topic_info(self):
        return None, {"/status/base_status": object()}

    def read_messages(self, topics=None, raw=False):
        payloads = [
            (0.00, b"first"),
            (0.22, b"second"),
            (0.36, b"third"),
        ]
        for stamp, payload in payloads:
            yield (
                "/status/base_status",
                ("exr_msgs/MobileBaseStatus", payload, "fake-md5"),
                _Stamp(stamp),
            )
""",
            encoding="utf-8",
        )
        (fake_modules / "ros_opentelemetry_py.py").write_text(
            """
class _SpanContext:
    is_valid = False

class _Span:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def set_attribute(self, name, value):
        pass

    def get_span_context(self):
        return _SpanContext()

class _Tracer:
    def start_as_current_span(self, name):
        return _Span()

def setup_tracer(name):
    pass

def record_node_heartbeat(name):
    pass

def get_tracer(name):
    return _Tracer()

def emit_log(message):
    pass

def record_bag_topic_message(bag_path, original_topic, instrumented_topic, status):
    pass

def record_bag_topic_failure(bag_path, original_topic, instrumented_topic, failure_type, count=1):
    pass

def record_bag_topic_latency(bag_path, original_topic, instrumented_topic, latency_seconds):
    pass

def record_bag_replay_duration(bag_path, original_topic, instrumented_topic, duration_seconds):
    pass

def force_flush():
    pass
""",
            encoding="utf-8",
        )
        bag = Path(temp_dir) / "timed-base-status.bag"
        bag.write_bytes(b"fake bag; fake rosbag module supplies records")
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["PYTHONPATH"] = (
            str(fake_modules)
            + os.pathsep
            + env.get("PYTHONPATH", "")
        )

        process = subprocess.Popen(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "3",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        processed_at = []
        stdout_lines = []
        assert process.stdout is not None
        for line in process.stdout:
            stdout_lines.append(line)
            if '"event": "message-replayed"' in line:
                processed_at.append(time.monotonic())
        stderr = process.stderr.read() if process.stderr is not None else ""
        returncode = process.wait(timeout=15)

        assert returncode == 0, stderr + "".join(stdout_lines)
        assert len(processed_at) == 3
        wall_gaps = [
            processed_at[index] - processed_at[index - 1]
            for index in range(1, len(processed_at))
        ]
        assert wall_gaps[0] >= 0.18
        assert wall_gaps[1] >= 0.10

        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        assert replay_manifest["replay_timing"] == {
            "preserve_timing": True,
            "source_gap_seconds": [0.22, 0.14],
            "sleep_seconds": [0.22, 0.14],
        }


def test_bounded_replay_manifest_ties_trace_to_processed_messages():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["OTEL_SDK_DISABLED"] = "true"
    env["LD_LIBRARY_PATH"] = os.pathsep.join(
        ["/opt/ros/noetic/lib", env.get("LD_LIBRARY_PATH", "")]
    )
    env["PYTHONPATH"] = os.pathsep.join(
        [
            "/opt/ros/noetic/lib/python3/dist-packages",
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "3",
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
        manifest_log = json.loads(result.stdout.strip().splitlines()[-1])
        assert manifest_log["event"] == "replay-manifest-written"
        assert manifest_log["manifest_path"] == str(manifest)

        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        assert replay_manifest["bag_path"] == str(bag)
        assert replay_manifest["original_topic"] == "/status/base_status"
        assert replay_manifest["base_status_topic"] == "/status/base_status"
        assert replay_manifest["replay_trace_id"]
        assert replay_manifest["root_trace_id"] == replay_manifest["replay_trace_id"]
        assert replay_manifest["message_count"] == 3
        assert len(replay_manifest["messages"]) == 3
        for sequence, message in enumerate(replay_manifest["messages"]):
            assert message["sequence"] == sequence
            assert isinstance(message["bag_timestamp"], float)
            assert message["message_type"] == "exr_msgs/MobileBaseStatus"
            assert len(message["payload_hash"]) == 64


def test_bounded_replay_manifest_includes_backend_query_keys_and_result_summary():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["OTEL_SDK_DISABLED"] = "true"
    env["LD_LIBRARY_PATH"] = os.pathsep.join(
        ["/opt/ros/noetic/lib", env.get("LD_LIBRARY_PATH", "")]
    )
    env["PYTHONPATH"] = os.pathsep.join(
        [
            "/opt/ros/noetic/lib/python3/dist-packages",
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "2",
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
        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        assert replay_manifest["replay_status"] == "success"
        assert replay_manifest["failure_count"] == 0
        assert replay_manifest["duration_seconds"] >= 0.0
        assert replay_manifest["message_count"] == 2

        query_hints = replay_manifest["backend_query_hints"]
        assert query_hints["jaeger"]["trace_id"] == replay_manifest["replay_trace_id"]
        assert (
            query_hints["jaeger"]["api_path"]
            == f"/api/traces/{replay_manifest['replay_trace_id']}"
        )
        assert replay_manifest["replay_trace_id"] in query_hints["loki"]["logql"]
        assert "trace_id" in query_hints["loki"]["logql"]
        assert replay_manifest["messages"][0]["payload_hash"] in query_hints["loki"][
            "first_message_logql"
        ]
        assert "rosbag_replay_messages_total" in query_hints["prometheus"][
            "messages_total"
        ]
        assert 'status="ok"' in query_hints["prometheus"]["messages_total"]
        assert "rosbag_replay_failures_total" in query_hints["prometheus"][
            "failures_total"
        ]
        assert "rosbag_replay_duration_seconds" in query_hints["prometheus"][
            "duration_seconds"
        ]
        assert "rosbag_replay_processing_latency_seconds" in query_hints[
            "prometheus"
        ]["processing_latency_seconds"]
        assert query_hints["grafana"]["dashboard_uid"] == "ros1-rosbag-replay"
        assert query_hints["grafana"]["dashboard_api_path"] == (
            "/api/dashboards/uid/ros1-rosbag-replay"
        )
        assert query_hints["grafana"]["prometheus_datasource_uid"] == "Prometheus"
        assert query_hints["grafana"]["loki_datasource_uid"] == "Loki"


def test_bounded_replay_creates_one_jaeger_root_trace_with_message_children():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir, _JaegerLikeOtlpEndpoint() as jaeger:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = jaeger.url
        env["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"{jaeger.url}/v1/traces"
        env["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = f"{jaeger.url}/v1/metrics"
        env["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = f"{jaeger.url}/v1/logs"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "3",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )

        assert result.returncode == 0, result.stderr + result.stdout
        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        trace = jaeger.trace(replay_manifest["root_trace_id"])
        spans = trace["data"][0]["spans"]
        root_spans = [
            span
            for span in spans
            if span["operationName"] == "bag replay topic"
            and span["references"] == []
        ]
        assert len(root_spans) == 1

        message_spans = [
            span
            for span in spans
            if span["operationName"] == "bag replay publish message"
        ]
        assert len(message_spans) == replay_manifest["message_count"] == 3
        assert {
            span["references"][0]["spanID"] for span in message_spans
        } == {root_spans[0]["spanID"]}


def test_prometheus_exposes_total_processed_replay_message_count():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir, _JaegerLikeOtlpEndpoint() as telemetry:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = telemetry.url
        env["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"{telemetry.url}/v1/traces"
        env["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = f"{telemetry.url}/v1/metrics"
        env["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = f"{telemetry.url}/v1/logs"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "3",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )

        assert result.returncode == 0, result.stderr + result.stdout
        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        query = (
            'ros1_otel_rosbag_replay_messages_total{'
            f'bag_path="{replay_manifest["bag_path"]}",'
            f'original_topic="{replay_manifest["original_topic"]}",'
            f'instrumented_topic="{replay_manifest["instrumented_topic"]}",'
            'status="ok"}'
        )
        response = telemetry.prometheus_query(query)
        results = response["data"]["result"]

        assert len(results) == 1
        metric = results[0]["metric"]
        assert metric["bag_path"] == replay_manifest["bag_path"]
        assert metric["original_topic"] == "/status/base_status"
        assert metric["instrumented_topic"] == "/telemetry_bag/status/base_status"
        assert float(results[0]["value"][1]) >= replay_manifest["message_count"] == 3


def test_prometheus_exposes_replay_failure_count_for_validation_failures():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir, _JaegerLikeOtlpEndpoint() as telemetry:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = telemetry.url
        env["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"{telemetry.url}/v1/traces"
        env["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = f"{telemetry.url}/v1/metrics"
        env["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = f"{telemetry.url}/v1/logs"

        success = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "3",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )

        assert success.returncode == 0, success.stderr + success.stdout
        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        success_query = (
            'ros1_otel_rosbag_replay_failures_total{'
            f'bag_path="{replay_manifest["bag_path"]}",'
            f'original_topic="{replay_manifest["original_topic"]}",'
            f'instrumented_topic="{replay_manifest["instrumented_topic"]}",'
            'failure_type="validation"}'
        )
        success_results = telemetry.prometheus_query(success_query)["data"]["result"]

        assert len(success_results) == 1
        assert float(success_results[0]["value"][1]) == 0

        missing_topic = "/status/not_base_status"
        failure_manifest = Path(temp_dir) / "bag-replay-missing-topic.json"
        failure = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--topic",
                missing_topic,
                "--limit",
                "3",
                "--manifest",
                str(failure_manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )

        assert failure.returncode == 1
        assert not failure_manifest.exists()

        failure_query = (
            'ros1_otel_rosbag_replay_failures_total{'
            f'bag_path="{replay_manifest["bag_path"]}",'
            f'original_topic="{missing_topic}",'
            f'instrumented_topic="/telemetry_bag{missing_topic}",'
            'failure_type="validation"}'
        )
        failure_results = telemetry.prometheus_query(failure_query)["data"]["result"]

        assert len(failure_results) == 1
        assert float(failure_results[0]["value"][1]) >= 1


def test_replayer_fails_clearly_when_selected_topic_has_zero_messages():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            "/opt/ros/noetic/lib/python3/dist-packages",
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir, _JaegerLikeOtlpEndpoint() as telemetry:
        fake_modules = Path(temp_dir) / "fake_modules"
        fake_modules.mkdir()
        (fake_modules / "rosbag.py").write_text(
            """
class Bag:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def get_type_and_topic_info(self):
        return None, {"/status/base_status": object()}

    def read_messages(self, topics=None, raw=False):
        return
        yield
""",
            encoding="utf-8",
        )
        bag = Path(temp_dir) / "empty-selected-topic.bag"
        bag.write_bytes(b"valid bag path; fake rosbag supplies topic metadata")
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["PYTHONPATH"] = os.pathsep.join([str(fake_modules), env["PYTHONPATH"]])
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = telemetry.url
        env["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"{telemetry.url}/v1/traces"
        env["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = f"{telemetry.url}/v1/metrics"
        env["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = f"{telemetry.url}/v1/logs"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--topic",
                "/status/base_status",
                "--limit",
                "3",
                "--no-preserve-timing",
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

        assert result.returncode == 1
        assert str(bag) in result.stderr
        assert "/status/base_status" in result.stderr

        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        assert replay_manifest["bag_path"] == str(bag)
        assert replay_manifest["original_topic"] == "/status/base_status"
        assert replay_manifest["message_count"] == 0
        assert replay_manifest["messages"] == []

        failure_query = (
            "ros1_otel_rosbag_replay_failures_total{"
            f'bag_path="{replay_manifest["bag_path"]}",'
            'original_topic="/status/base_status",'
            'instrumented_topic="/telemetry_bag/status/base_status",'
            'failure_type="validation"}'
        )
        failure_results = telemetry.prometheus_query(failure_query)["data"]["result"]

        assert len(failure_results) == 1
        assert float(failure_results[0]["value"][1]) >= 1


def test_prometheus_exposes_bounded_replay_duration_seconds():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir, _JaegerLikeOtlpEndpoint() as telemetry:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = telemetry.url
        env["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"{telemetry.url}/v1/traces"
        env["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = f"{telemetry.url}/v1/metrics"
        env["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = f"{telemetry.url}/v1/logs"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "3",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )

        assert result.returncode == 0, result.stderr + result.stdout
        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        query = (
            'ros1_otel_rosbag_replay_duration_seconds{'
            f'bag_path="{replay_manifest["bag_path"]}",'
            f'original_topic="{replay_manifest["original_topic"]}",'
            f'instrumented_topic="{replay_manifest["instrumented_topic"]}"'
            "}"
        )
        response = telemetry.prometheus_query(query)
        results = response["data"]["result"]

        assert len(results) == 1
        metric = results[0]["metric"]
        assert metric["bag_path"] == replay_manifest["bag_path"]
        assert metric["original_topic"] == "/status/base_status"
        assert metric["instrumented_topic"] == "/telemetry_bag/status/base_status"
        assert float(results[0]["value"][1]) > 0.0


def test_prometheus_exposes_per_message_replay_processing_latency_seconds():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir, _JaegerLikeOtlpEndpoint() as telemetry:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = telemetry.url
        env["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"{telemetry.url}/v1/traces"
        env["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = f"{telemetry.url}/v1/metrics"
        env["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = f"{telemetry.url}/v1/logs"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "3",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )

        assert result.returncode == 0, result.stderr + result.stdout
        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        query = (
            'ros1_otel_rosbag_replay_processing_latency_seconds{'
            f'bag_path="{replay_manifest["bag_path"]}",'
            f'original_topic="{replay_manifest["original_topic"]}",'
            f'instrumented_topic="{replay_manifest["instrumented_topic"]}"'
            "}"
        )
        response = telemetry.prometheus_query(query)
        results = response["data"]["result"]

        assert len(results) == 1
        metric = results[0]["metric"]
        assert metric["bag_path"] == replay_manifest["bag_path"]
        assert metric["original_topic"] == "/status/base_status"
        assert metric["instrumented_topic"] == "/telemetry_bag/status/base_status"
        assert float(results[0]["value"][1]) >= 0.0


def _attribute_value(value):
    kind = value.WhichOneof("value")
    if kind == "string_value":
        return value.string_value
    if kind == "int_value":
        return value.int_value
    if kind == "double_value":
        return value.double_value
    if kind == "bool_value":
        return value.bool_value
    return None


def _span_tags(span):
    return {tag["key"]: tag["value"] for tag in span["tags"]}


def _json_leaf_strings(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _json_leaf_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _json_leaf_strings(item)
    else:
        yield str(value)


def test_bounded_replay_message_spans_include_message_attributes():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir, _JaegerLikeOtlpEndpoint() as jaeger:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = jaeger.url
        env["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"{jaeger.url}/v1/traces"
        env["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = f"{jaeger.url}/v1/metrics"
        env["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = f"{jaeger.url}/v1/logs"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "3",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )

        assert result.returncode == 0, result.stderr + result.stdout
        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        trace = jaeger.trace(replay_manifest["root_trace_id"])
        message_spans = [
            span
            for span in trace["data"][0]["spans"]
            if span["operationName"] == "bag replay publish message"
        ]
        span_tags = [_span_tags(span) for span in message_spans]

        assert len(span_tags) == replay_manifest["message_count"] == 3
        assert [tags["message.sequence"] for tags in span_tags] == [0, 1, 2]
        assert [
            tags["bag.timestamp"] for tags in span_tags
        ] == [message["bag_stamp"] for message in replay_manifest["messages"]]
        assert all(tags["ros.message_type"] for tags in span_tags)
        assert all(
            isinstance(tags["processing.latency.seconds"], float)
            and tags["processing.latency.seconds"] >= 0.0
            for tags in span_tags
        )


def test_bounded_replay_emits_correlated_loki_logs_for_each_message():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir, _JaegerLikeOtlpEndpoint() as telemetry:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = telemetry.url
        env["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"{telemetry.url}/v1/traces"
        env["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = f"{telemetry.url}/v1/metrics"
        env["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = f"{telemetry.url}/v1/logs"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "3",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )

        assert result.returncode == 0, result.stderr + result.stdout
        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        response = telemetry.loki_query(replay_manifest["root_trace_id"])
        loki_lines = [
            json.loads(value[1])
            for stream in response["data"]["result"]
            for value in stream["values"]
        ]

        assert {line["event"] for line in loki_lines} >= {
            "replay-start",
            "replay-complete",
        }
        message_logs = [
            line for line in loki_lines if line["event"] == "message-replayed"
        ]
        assert len(message_logs) == replay_manifest["message_count"] == 3
        assert [line["sequence"] for line in message_logs] == [0, 1, 2]
        assert [
            line["bag_timestamp"] for line in message_logs
        ] == [message["bag_stamp"] for message in replay_manifest["messages"]]
        assert all(
            line["trace_id"] == replay_manifest["root_trace_id"]
            and len(line["span_id"]) == 16
            for line in message_logs
        )


def test_bounded_replay_stdout_is_json_log_stream_without_raw_payloads():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            "/opt/ros/noetic/lib/python3/dist-packages",
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir, _JaegerLikeOtlpEndpoint() as telemetry:
        fake_modules = Path(temp_dir) / "fake_modules"
        fake_modules.mkdir()
        (fake_modules / "rosbag.py").write_text(
            """
class _Stamp:
    def __init__(self, stamp):
        self.secs = int(stamp)
        self.nsecs = int(round((stamp - self.secs) * 1000000000))

class Bag:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def get_type_and_topic_info(self):
        return None, {"/status/base_status": object()}

    def read_messages(self, topics=None, raw=False):
        yield (
            "/status/base_status",
            ("exr_msgs/MobileBaseStatus", b"first-raw-payload", "fake-md5"),
            _Stamp(10.25),
        )
        yield (
            "/status/base_status",
            ("exr_msgs/MobileBaseStatus", b"second-raw-payload", "fake-md5"),
            _Stamp(10.75),
        )
""",
            encoding="utf-8",
        )
        bag = Path(temp_dir) / "stdout-json.bag"
        bag.write_bytes(b"fake bag; rosbag module supplies messages")
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["PYTHONPATH"] = os.pathsep.join([str(fake_modules), env["PYTHONPATH"]])
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = telemetry.url
        env["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"{telemetry.url}/v1/traces"
        env["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = f"{telemetry.url}/v1/metrics"
        env["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = f"{telemetry.url}/v1/logs"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "2",
                "--no-preserve-timing",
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
        stdout_logs = [
            json.loads(line) for line in result.stdout.strip().splitlines()
        ]
        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        assert stdout_logs
        assert all("event" in line for line in stdout_logs)
        message_logs = [
            line for line in stdout_logs if line["event"] == "message-replayed"
        ]
        assert len(message_logs) == replay_manifest["message_count"] == 2
        for sequence, line in enumerate(message_logs):
            assert line["trace_id"] == replay_manifest["root_trace_id"]
            assert len(line["span_id"]) == 16
            assert line["original_topic"] == "/status/base_status"
            assert line["sequence"] == sequence
            assert (
                line["bag_timestamp"]
                == replay_manifest["messages"][sequence]["bag_timestamp"]
            )

        exported_stdout = "\n".join(
            _json_leaf_strings({"stdout_logs": stdout_logs})
        )
        for forbidden_name in (
            "serialized_payload",
            "raw_payload",
            "payload_bytes",
            "payload_dump",
            "first-raw-payload",
            "second-raw-payload",
        ):
            assert forbidden_name not in exported_stdout


def test_bounded_replay_attaches_optional_safe_scalar_base_status_fields():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir, _JaegerLikeOtlpEndpoint() as telemetry:
        fake_modules = Path(temp_dir) / "fake_modules"
        fake_modules.mkdir()
        (fake_modules / "rosbag.py").write_text(
            """
class _Stamp:
    def __init__(self, stamp):
        self.secs = int(stamp)
        self.nsecs = int(round((stamp - self.secs) * 1000000000))

class _ScalarBaseStatus:
    __slots__ = [
        "header",
        "battery_voltage",
        "battery_charge_percentage",
        "charging",
        "motion_state",
        "error_codes",
    ]
    _slot_types = [
        "std_msgs/Header",
        "float32",
        "float32",
        "bool",
        "uint8",
        "uint8[]",
    ]

    def deserialize(self, payload):
        self.header = object()
        self.battery_voltage = 37.5
        self.battery_charge_percentage = 92.25
        self.charging = True
        self.motion_state = 3
        self.error_codes = [1, 2, 3]

class _MissingScalarBaseStatus:
    __slots__ = ["header", "error_codes"]
    _slot_types = ["std_msgs/Header", "uint8[]"]

    def deserialize(self, payload):
        self.header = object()
        self.error_codes = [9]

class Bag:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def get_type_and_topic_info(self):
        return None, {"/status/base_status": object()}

    def read_messages(self, topics=None, raw=False):
        yield (
            "/status/base_status",
            ("exr_msgs/MobileBaseStatus", b"scalar-fields", "fake-md5", (0, 0), _ScalarBaseStatus),
            _Stamp(1.0),
        )
        yield (
            "/status/base_status",
            ("exr_msgs/MobileBaseStatus", b"missing-fields", "fake-md5", (0, 0), _MissingScalarBaseStatus),
            _Stamp(1.1),
        )
""",
            encoding="utf-8",
        )
        bag = Path(temp_dir) / "base-status-fields.bag"
        bag.write_bytes(b"fake bag; rosbag module supplies messages")
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        env["PYTHONPATH"] = os.pathsep.join([str(fake_modules), env["PYTHONPATH"]])
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = telemetry.url
        env["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"{telemetry.url}/v1/traces"
        env["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = f"{telemetry.url}/v1/metrics"
        env["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = f"{telemetry.url}/v1/logs"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "2",
                "--no-preserve-timing",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )

        assert result.returncode == 0, result.stderr + result.stdout
        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        trace = telemetry.trace(replay_manifest["root_trace_id"])
        span_tags = [
            _span_tags(span)
            for span in trace["data"][0]["spans"]
            if span["operationName"] == "bag replay publish message"
        ]
        response = telemetry.loki_query(replay_manifest["root_trace_id"])
        message_logs = [
            json.loads(value[1])
            for stream in response["data"]["result"]
            for value in stream["values"]
            if json.loads(value[1]).get("event") == "message-replayed"
        ]

        expected_fields = {
            "battery_voltage": 37.5,
            "battery_charge_percentage": 92.25,
            "charging": True,
            "motion_state": 3,
        }
        assert replay_manifest["message_count"] == 2
        assert replay_manifest["messages"][0]["base_status_fields"] == expected_fields
        assert "base_status_fields" not in replay_manifest["messages"][1]
        for name, value in expected_fields.items():
            assert span_tags[0][f"base_status.{name}"] == value
        assert "base_status.error_codes" not in span_tags[0]
        assert "base_status.battery_voltage" not in span_tags[1]
        assert message_logs[0]["base_status_fields"] == expected_fields
        assert "base_status_fields" not in message_logs[1]


def test_bounded_replay_exports_only_hashes_and_safe_payload_scalars():
    root = _workspace_root()
    replayer = root / "catkin_ws/src/ros_opentelemetry_examples/scripts/bag_topic_replayer.py"
    bag = root / "exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag"

    env = os.environ.copy()
    env["ROS_MASTER_URI"] = "http://127.0.0.1:9"
    env["ROS1_OTEL_ROOT"] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(root / "catkin_ws/src/ros_opentelemetry_py/src"),
            str(root / "catkin_ws/devel/lib/python3/dist-packages"),
            env.get("PYTHONPATH", ""),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir, _JaegerLikeOtlpEndpoint() as telemetry:
        manifest = Path(temp_dir) / "bag-replay-status_base_status.json"
        raw_payload = {}
        env["OTEL_EXPORTER_OTLP_ENDPOINT"] = telemetry.url
        env["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"{telemetry.url}/v1/traces"
        env["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] = f"{telemetry.url}/v1/metrics"
        env["OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"] = f"{telemetry.url}/v1/logs"

        result = subprocess.run(
            [
                str(replayer),
                "--bag",
                str(bag),
                "--limit",
                "3",
                "--manifest",
                str(manifest),
            ],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )

        assert result.returncode == 0, result.stderr + result.stdout
        with manifest.open(encoding="utf-8") as manifest_file:
            replay_manifest = json.load(manifest_file)

        import rosbag

        with rosbag.Bag(str(bag)) as source_bag:
            for index, (_topic, raw_message, _stamp) in enumerate(
                source_bag.read_messages(
                    topics=[replay_manifest["original_topic"]], raw=True
                )
            ):
                if index >= replay_manifest["message_count"]:
                    break
                raw_payload[index] = raw_message[1]

        trace = telemetry.trace(replay_manifest["root_trace_id"])
        span_tags = [
            _span_tags(span)
            for span in trace["data"][0]["spans"]
            if span["operationName"] == "bag replay publish message"
        ]
        response = telemetry.loki_query(replay_manifest["root_trace_id"])
        loki_lines = [
            json.loads(value[1])
            for stream in response["data"]["result"]
            for value in stream["values"]
        ]
        message_logs = [
            line for line in loki_lines if line["event"] == "message-replayed"
        ]

        assert len(raw_payload) == replay_manifest["message_count"] == 3
        assert len(span_tags) == len(message_logs) == 3
        manifest_payload_sizes = [
            message["payload_size_bytes"] for message in replay_manifest["messages"]
        ]
        expected_payload_sizes = [len(raw_payload[index]) for index in range(3)]
        assert manifest_payload_sizes == expected_payload_sizes
        assert [tags["payload_size_bytes"] for tags in span_tags] == expected_payload_sizes
        assert [
            line["payload_size_bytes"] for line in message_logs
        ] == expected_payload_sizes

        exported_text = "\n".join(
            _json_leaf_strings(
                {
                    "manifest": replay_manifest,
                    "spans": span_tags,
                    "logs": message_logs,
                }
            )
        )
        forbidden_names = (
            "serialized_payload",
            "raw_payload",
            "payload_bytes",
            "payload_dump",
        )
        for forbidden_name in forbidden_names:
            assert forbidden_name not in exported_text
        for payload in raw_payload.values():
            assert payload.hex() not in exported_text
            assert base64.b64encode(payload).decode("ascii") not in exported_text
