# Initializer phase

Read `.harness/project_spec.md`. It was produced by the external grill-with-docs session and locked by the user. Build the project foundation for this existing ROS 1 codebase refactor.

Steps:

1. Read `.harness/project_spec.md` and `.harness/CONTEXT.md` in full.
2. Read `.harness/supplementary_docs.txt` if it exists, but only the paths. Reference the docs lazily as you need them — do not dump their contents into your reasoning.
3. Read `.harness/docs/adr/` if present, for any architecture decisions already made.
4. Inventory the existing repository and prepare the harness baseline per the instructions in `.codex/agents/initializer.toml`.
5. Write `init.sh` and confirm `init.sh --check` returns 0.
6. Write `.harness/feature_list.json` with the target number of features (recorded in `project_spec.md` under "Harness configuration"). Default 60.
7. If the repository has no commits, create a baseline commit after confirming `.gitignore` excludes generated outputs and local state.
8. Append your entry to `.harness/claude-progress.txt`.

When you are done, print exactly:

```
INITIALIZER_DONE
features: <N>
commit: <short sha>
```

And exit. The orchestrator parses this output to confirm you completed.
