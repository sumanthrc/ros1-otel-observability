# QA phase — cycle {CYCLE_NUMBER}

Every feature in `.harness/feature_list.json` is currently marked `passes: true`. Your job is to find out which of those claims are lies.

This is QA cycle {CYCLE_NUMBER} of {MAX_CYCLES}. Prior cycle results (if any) are in `.harness/qa_report.json` from the previous run.

## Steps

Follow the instructions in `.codex/agents/qa_agent.toml`. Highlights:

1. Read `project_spec.md`, `feature_list.json`, and prior `qa_report.json` if it exists.
2. Start the application via `./init.sh` (it should already be running, but verify).
3. For each feature, re-test it end-to-end. Browser features → Playwright. Backend → HTTP requests. CLI → subprocess invocation.
4. Probe failure modes the acceptance steps don't cover.
5. Cross-check feature combinations.
6. Score the four criteria.
7. Write `.harness/qa_report.json` per the schema in `AGENTS.md`.
8. For every critical, flip that feature's `passes` field back to `false` in `feature_list.json`. This is the only write you may perform.
9. Append a summary entry to `claude-progress.txt`.

## Output

When you finish, print exactly:

```
QA_DONE
verdict: <pass|fail>
criticals: <count>
minors: <count>
```

And exit. The orchestrator parses this.

## Calibration reminder

Be harsh. The harness has 3 QA cycles to converge — being too lenient on cycle 1 wastes a cycle, and lets bad code accumulate. If you find yourself rationalizing why a bug isn't really a bug, mark it critical and let the coding agents fix it.

You are read-only on the codebase. You cannot modify it. The fact that you cannot is a feature of the design — it forces you to evaluate externally rather than fix-and-rationalize. Trust this constraint.
