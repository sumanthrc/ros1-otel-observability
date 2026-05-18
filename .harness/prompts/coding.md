# Coding phase — feature {FEATURE_ID}

You are working on EXACTLY ONE feature. When you finish (success or failure), you exit. Another fresh coding agent will pick up the next feature.

## Your feature

```json
{FEATURE_JSON}
```

This is attempt {ATTEMPT_NUMBER} of {MAX_ATTEMPTS}. Prior attempt notes (if any):

```
{PRIOR_ATTEMPT_NOTES}
```

## Steps

Follow the bearings ritual from `.codex/agents/coding_agent.toml` first. Then implement the feature using the TDD skill at `.codex/skills/tdd/SKILL.md`.

If you get stuck on a non-obvious bug, switch to the diagnose skill at `.codex/skills/diagnose/SKILL.md`.

## Done definition

You are done when:

1. Your acceptance test passes (the one you wrote in the RED step).
2. The full test suite passes.
3. `./init.sh --check` returns 0.
4. `git status` shows only changes relevant to feature {FEATURE_ID}.

Then:

1. `git add -A && git commit -m "feat({FEATURE_ID}): <description>"`.
2. Update `.harness/feature_list.json`: set this feature's `passes: true`, increment `attempts`, set `last_attempt_at` to the current ISO timestamp, set `last_error: null`.
3. Append to `.harness/claude-progress.txt`.
4. Print exactly `CODING_DONE_PASS feature={FEATURE_ID}` and exit.

## Failure definition

If you cannot complete the feature after a real attempt:

1. Revert partial work: `git checkout -- . && git clean -fd`.
2. Update the feature record: increment `attempts`, set `last_attempt_at`, set `last_error` to a one-line summary, leave `passes: false`.
3. Append a detailed note to `.harness/claude-progress.txt` — what you tried, why it didn't work, what the next agent should try.
4. Print exactly `CODING_DONE_FAIL feature={FEATURE_ID} reason="<short reason>"` and exit.

## Scope discipline

You are one of N agents. Each works on one feature. If every agent rewrites things outside its scope, the codebase becomes incoherent. Note adjacent issues in `claude-progress.txt`; do not fix them.
