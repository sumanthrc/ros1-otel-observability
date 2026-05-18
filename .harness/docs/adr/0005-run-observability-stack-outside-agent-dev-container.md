# Run the observability stack outside the agent dev container

The Jaeger, Prometheus, Loki, and Grafana containers will be started by the host or an outer runner, not by agents inside the agent dev container. The agent dev container will join the same Docker network and verify telemetry by running ROS 1 workloads and querying the observability service APIs, preserving the rule that agents can only access the mounted `ros1-otel/` workspace and cannot control the host Docker daemon.
