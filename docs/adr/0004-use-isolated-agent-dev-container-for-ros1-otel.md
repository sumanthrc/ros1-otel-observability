# Use an isolated agent dev container for ros1-otel

Agents working on the ROS 1 telemetry implementation will run inside an agent dev container that mounts only the top-level `ros1-otel/` workspace. The container can grant broad permissions internally, but it must not mount the whole repository, the host filesystem, or the host Docker socket, because the purpose of the setup is to let agents work freely while constraining their file access to the ROS 1 telemetry workspace.
