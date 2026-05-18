# Standing instructions for all agents in this harness

These rules apply to every autonomous harness agent (initializer, coding, QA). Per-agent files in `.codex/agents/` add role-specific instructions on top.

## File contracts

These files are sacred. Their schemas are not yours to redesign.

### `.harness/feature_list.json`

The source of truth for project scope. Schema:

```json
{
  "project": "<short name>",
  "spec_version": 1,
  "created_at": "<ISO timestamp>",
  "features": [
    {
      "id": "F001",
      "category": "functional" | "non_functional" | "infra",
      "priority": "p0" | "p1" | "p2",
      "description": "<one-line description of user-observable behavior>",
      "acceptance_steps": ["step 1", "step 2", "..."],
      "passes": false,
      "attempts": 0,
      "last_attempt_at": null,
      "last_error": null
    }
  ]
}
```

Rules:

1. The initializer writes this file once.
2. Coding agents can flip `passes` from `false` to `true`, increment `attempts`, and update `last_attempt_at` and `last_error`. Nothing else.
3. The QA agent can flip `passes` from `true` to `false` when a critical bug is confirmed, and must write a corresponding entry to `qa_report.json`. Nothing else.
4. **It is unacceptable to add, remove, edit descriptions, or change acceptance steps after initialization.** If scope appears wrong, halt and surface the issue. Do not silently rewrite the contract.

### `.harness/claude-progress.txt`

Append-only log. Newest entry at the bottom. Format:

```
[<ISO timestamp>] [<agent_name>] [<phase>] <one-line summary>
  files_changed: <list>
  git_sha: <short sha>
  notes: <optional, 1-3 lines>
---
```

Never edit prior entries. Never reorder. The bottom-most entry is the most recent.

### `.harness/qa_report.json`

Overwritten each QA pass. Schema:

```json
{
  "verdict": "pass" | "fail",
  "cycle": <integer, 1-indexed>,
  "evaluated_at": "<ISO timestamp>",
  "criticals": [
    {
      "feature_id": "F023",
      "criterion": "feature_completeness" | "functionality" | "code_quality" | "design",
      "evidence": "<reproduction steps, file/line refs, screenshot path>",
      "severity": "blocker"
    }
  ],
  "minors": [
    {
      "feature_id": "F031",
      "criterion": "<same enum>",
      "evidence": "<...>",
      "severity": "nit" | "polish"
    }
  ],
  "criteria_scores": {
    "feature_completeness": 0.0-1.0,
    "functionality": 0.0-1.0,
    "code_quality": 0.0-1.0,
    "design": 0.0-1.0
  }
}
```

A run passes when `verdict == "pass"`, `criticals == []`, and all features have `passes == true`.

## Context discipline

Drawn directly from Anthropic's context engineering guidance:

1. **Just-in-time over eager loading.** Use `grep`, `glob`, file reads on demand. Do not dump entire source trees or doc sets into your context.
2. **Read the smallest unit you need.** If you need one function, read that function. Use `view_range` to scope file reads.
3. **Write notes to disk, not into prompts.** If you discover something useful for future agents, append it to `claude-progress.txt` or update `CONTEXT.md`. Do not assume the next agent will see your current context.
4. **The bearings ritual.** Every fresh agent session starts by reading: `pwd`, last 20 lines of `claude-progress.txt`, last 10 git commit subjects, `feature_list.json`, and running `./init.sh --check` if it exists. No exceptions.

## Working state hygiene

End every session with the repo in a state suitable for merging to main:

- No uncommitted changes (commit or stash with explanation).
- No broken tests in the test suite. If you broke something unrelated, fix it or revert.
- No half-implemented features. If you ran out of time on a feature, revert the partial work and append a note.
- `init.sh` still runs cleanly.

## Skill usage

When a Matt Pocock skill is available in `.codex/skills/`, invoke it the way the skill instructs. The skills are:

- `tdd` — Red-green-refactor loop. Used by `coding_agent` for every feature.
- `diagnose` — Disciplined bug investigation. Used by `coding_agent` reactively when a test fails unexpectedly.

You may not invoke skills not listed here. If you think you need one, halt and surface the request to the orchestrator.

## What to do when stuck

If you cannot make progress on the current feature after a reasonable attempt:

1. Append a clear note to `claude-progress.txt` explaining what you tried and why it failed.
2. Update the feature's `last_error` field with a one-line summary.
3. Increment `attempts`.
4. Do NOT mark `passes: true`. Do NOT silently move on.
5. Exit. The orchestrator will spawn a fresh agent for the next attempt or halt if the cap is reached.

Honest failure is better than fabricated success. The orchestrator is designed to handle 2 attempts per feature; use them.
