# ros1-otel

Native ROS 1 telemetry workspace being refactored into a focused rosbag telemetry replayer.

The workspace is intentionally self-contained so an isolated agent dev container can mount only this directory and still access the local skills, glossary, ADRs, Docker setup, catkin packages, and verification loop.

## Layout

- `catkin_ws/` - ROS Noetic catkin workspace.
- `docker/` - isolated agent dev container image and entrypoint.
- `observability/` - OpenTelemetry Collector, Prometheus, Loki, and Grafana configuration.
- `scripts/verify_telemetry_slice.sh` - legacy deterministic feedback loop, to be replaced by the rosbag replay verification flow described in `.harness/project_spec.md`.
- `.agents/skills/` - curated local skill copies for isolated agents.
- `CONTEXT.md` and `docs/adr/` - local glossary and decisions.

## Host Startup

Start the observability stack from the host, from the `ros1-otel/` directory:

```bash
docker compose -f docker-compose.observability.yml up -d
```

Start the agent dev container from the host:

```bash
docker compose -f docker-compose.agent.yml up -d --build
docker compose -f docker-compose.agent.yml exec agent bash
```

Before asking Codex to work on implementation, verify the container boundary:

```bash
docker compose -f docker-compose.agent.yml exec agent scripts/check_agent_sandbox.sh
```

This should confirm the agent is non-root, can write only to the mounted workspace, cannot see the host Docker socket, and has Codex state scoped under the workspace.

The agent container also runs with a read-only root filesystem, dropped Linux capabilities, and `no-new-privileges`; `/tmp` and `/var/tmp` are tmpfs scratch spaces.

The agent image includes Codex CLI. Provide authentication at runtime, not in the image:

```bash
export OPENAI_API_KEY="..."
docker compose -f docker-compose.agent.yml up -d --build
docker compose -f docker-compose.agent.yml exec agent codex --version
```

Alternatively, run `codex --login` inside the container. The compose file sets `HOME=/workspace/ros1-otel/.home`, and `.home/` is ignored so CLI login state is not committed.

Spawn an interactive Codex agent inside the isolated workspace:

```bash
docker compose -f docker-compose.agent.yml exec agent codex
```

For non-interactive runs, use the CLI execution mode available in your installed Codex version:

```bash
docker compose -f docker-compose.agent.yml exec agent codex exec \
  "Read AGENTS.md, then run scripts/verify_telemetry_slice.sh and fix the first failing telemetry assertion."
```

Run one write-capable agent per workspace at a time unless you add separate worktrees or separate mounted workspace copies.

The telemetry verification loop requires network access to the shared Docker network. Treat the container as the sandbox boundary and avoid Codex modes that disable network access when running `scripts/verify_telemetry_slice.sh`.

## Autonomous Harness

The autonomous harness starts after the external `grill-with-docs` session. The approved handoff files are already present in `.harness/project_spec.md`, `.harness/CONTEXT.md`, and `.harness/APPROVED`.

Run the loop from inside the agent container:

```bash
python3 .harness/harness.py
```

If a prior run halted after writing `.harness/orchestrator_state.json`, resume instead:

```bash
python3 .harness/harness.py --resume
```

The first phase is `initializer`; there is no interactive grill phase inside this loop.

## Replay Verification

From inside the ROS 1 Noetic agent container workspace, run the replay verification loop with one command:

```bash
scripts/verify_bag_topic_replay.sh
```

The command runs a bounded Verification Replay of 10 messages from the default Base Status Topic, validates the Replay Manifest against the source rosbag, fails if the configured Base Status Topic is missing, and checks replay evidence in Jaeger, Loki, Prometheus, and the Grafana replay dashboard datasource paths.

## Developer Checks

From the host, run the complete developer check inside the agent container:

```bash
docker compose -f docker-compose.agent.yml exec agent scripts/dev_check.sh
```

To set a deterministic run identifier for Jaeger/Loki/Prometheus lookups:

```bash
docker compose -f docker-compose.agent.yml exec agent bash -lc \
  'RUN_ID="dev-$(date +%s)" scripts/dev_check.sh'
```

Inside the agent container, the equivalent command is:

```bash
scripts/dev_check.sh
```

`scripts/dev_check.sh` runs, in order:

1. `scripts/check_agent_sandbox.sh`
2. `catkin build --catkin-make-args run_tests`
3. `catkin_test_results catkin_ws/build`
4. `scripts/verify_telemetry_slice.sh`

For a faster local loop when observability is not needed, run only the focused tests inside the agent container:

```bash
source /opt/ros/noetic/setup.bash
cd catkin_ws
catkin build --catkin-make-args run_tests
catkin_test_results build
```

Run the full telemetry verification directly inside the agent container:

```bash
scripts/verify_telemetry_slice.sh
```

Or with an explicit run identifier:

```bash
RUN_ID="manual-$(date +%s)" scripts/verify_telemetry_slice.sh
```

The final verification flow should exercise the rosbag base-status replayer and query Jaeger, Loki, Prometheus, and Grafana for correlated telemetry evidence. Until the refactor lands, legacy scripts may still exercise the older service/topic/actionlib Telemetry Slices.
