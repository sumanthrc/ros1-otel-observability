# Agent Instructions

This workspace is the isolated ROS 1 telemetry workspace. Agents working here should assume the container mounts only this directory and cannot read the parent repository.

## Workspace Boundary

- Read and write only within this `ros1-otel` workspace.
- Do not rely on the parent `ai_sandbox` directory being mounted.
- Do not require the host Docker socket, Docker-in-Docker, or privileged container access.
- Verify observability by querying services on the shared Docker network.
- Run Codex CLI from inside this container when using Mode B. Keep credentials runtime-only through `OPENAI_API_KEY` or `codex --login`; do not bake credentials into images or committed files.
- Treat the Docker container as the sandbox boundary. Do not use a Codex execution mode that disables network access when running the telemetry verification loop, because the loop must query Jaeger, Prometheus, Loki, Grafana, and the OpenTelemetry Collector.
- Before implementation work, run `scripts/check_agent_sandbox.sh` and stop if it fails.

## Agent Skills

Use the vendored skills in `.agents/skills/` when their trigger conditions apply.

Before implementing telemetry behavior, read `docs/reference/ros2-opentelemetry-notes.md` for the stable ROS 2 design ideas that should carry into the native ROS 1 implementation.

### Architecture Decisions

- Use `grill-with-docs` when a design branch is unresolved or a decision needs to be challenged against `CONTEXT.md` and `docs/adr/`.
- Keep domain terms in `CONTEXT.md`.
- Keep durable implementation decisions in `docs/adr/`.

### Implementation

- Use `tdd` for feature work. Build one vertical tracer bullet at a time.
- Use `diagnose` when the verification loop fails or telemetry propagation breaks.
- Use `to-issues` to break approved plans into independently grabbable agent slices.
- Use `handoff` before ending a long run so another agent can continue without rereading everything.
- Use `setup-matt-pocock-skills` once this workspace has an issue tracker convention.

## Verification Contract

The main feedback loop should be a deterministic script that:

1. Starts or assumes the observability stack is available on the shared Docker network.
2. Runs the ROS 1 rosbag telemetry replayer against the default bag with a bounded message count.
3. Verifies the configured base status topic exists and fails if it does not.
4. Queries Jaeger for the replay trace and per-message spans.
5. Queries Loki for structured logs containing the same trace/span identifiers.
6. Queries Prometheus for replay message count, failure count, duration, and latency metrics.
7. Queries Grafana for the replay dashboard or datasource-backed visualization path.
8. Returns non-zero if any required telemetry signal is missing.

The loop must return non-zero on failure so agents can use it from `tdd` and `diagnose`.
