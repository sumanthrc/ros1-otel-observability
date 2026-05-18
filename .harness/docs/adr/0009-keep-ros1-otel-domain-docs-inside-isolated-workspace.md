# Keep ros1-otel domain docs inside the isolated workspace

The ROS 1 telemetry workspace will carry its own `CONTEXT.md` and `docs/adr/` copies inside `ros1-otel/` so agents running in the isolated dev container can read the glossary and architectural decisions without mounting the parent workspace. The parent-level documents may describe the broader planning history, but implementation agents should treat the docs inside `ros1-otel/` as their local source of truth.
