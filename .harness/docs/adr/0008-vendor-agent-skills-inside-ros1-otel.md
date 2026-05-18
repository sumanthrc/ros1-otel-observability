# Vendor agent skills inside ros1-otel

The isolated ROS 1 agent dev container will use a curated copy of the required agent skills under `ros1-otel/.agents/skills/` instead of mounting the parent workspace's `.agents/` directory. This preserves the rule that the container only needs the `ros1-otel/` workspace mounted while still giving agents the local skill contracts needed for TDD, diagnosis, issue slicing, handoff, and architecture grilling.
