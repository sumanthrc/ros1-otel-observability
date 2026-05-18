# Autonomous Build Harness for Codex CLI

A three-agent autonomous harness for building from a human-approved spec. The grill-with-docs session happens outside this loop and produces the handoff files the initializer consumes.

For this `ros1-otel` workspace, the external grill handoff is already present:

- `.harness/project_spec.md`
- `.harness/CONTEXT.md`
- `.harness/APPROVED`

Start the loop from inside the agent container:

```bash
python3 .harness/harness.py
```

If a prior run halted after creating `.harness/orchestrator_state.json`, resume instead:

```bash
python3 .harness/harness.py --resume
```

This is a hybrid of:

- Anthropic's [Effective Harnesses for Long-Running Agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) (Nov 2025) — the initializer + coding-agent + feature-list pattern.
- Anthropic's [Harness Design for Long-Running Application Development](https://www.anthropic.com/engineering/harness-design-long-running-apps) (Mar 2026) — the planner + generator + evaluator GAN-style loop.
- Anthropic's [Effective Context Engineering for AI Agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) (Sep 2025) — file-based memory, just-in-time retrieval, no eager loading.
- Matt Pocock's [grill-with-docs / tdd / diagnose skills](https://github.com/mattpocock/skills).
- OpenAI's [Codex CLI Subagents](https://developers.openai.com/codex/subagents) — the runtime substrate.

Built on Codex CLI's native subagent primitives. Skills are SKILL.md files (cross-vendor format) and work in Codex with no porting.

## Philosophy

Five non-negotiable principles drove every design decision:

1. **No agent grades its own work.** The QA agent is a different agent, sandboxed read-only, with a deliberately skeptical prompt and binary pass/fail criteria. Self-evaluation is the most reliable way to ship buggy code.
2. **Scope is fixed at initialization.** The initializer writes `feature_list.json` once. Later agents can flip `passes: true/false` and nothing else. Drift is structurally impossible.
3. **State lives on disk, not in context.** Every handoff between agents is a file. Crashes resume cleanly. Context windows stay small.
4. **Bounded iteration.** Per-feature cap, per-QA-round cap, wall-clock cap, dollar cap. Over-refinement is a known failure mode; bounds are how you prevent it.
5. **Just-in-time context.** Agents grep and read on demand. No eager loading of source trees or doc sets into prompts.

## The three agents

| Agent | Sandbox | Role | Inputs | Output |
|---|---|---|---|---|
| `initializer` | `workspace-write` | One-shot. Reads the external spec, inventories the existing repo, writes `feature_list.json`, checks `init.sh`, and creates a baseline commit if needed. | `project_spec.md` | `feature_list.json`, preserved baseline repo |
| `coding_agent` | `workspace-write` | One subprocess per feature. TDD loop, diagnose on bug, commit, flip `passes: true`. | One feature row | Updated `feature_list.json`, git commit, progress note |
| `qa_agent` | `read-only` | One-shot per QA round. Skeptical evaluation against criteria. Cannot modify code. | Running app + `feature_list.json` | `qa_report.json` |

## The loop

```
0. EXTERNAL GRILL (human-in-loop) → .harness/project_spec.md, .harness/CONTEXT.md, .harness/APPROVED
1. INITIALIZER (one-shot)        → feature_list.json (N features, all passes:false)
2. CODING LOOP (fan-out, per feature):
     for each feature where passes == false:
         spawn coding_agent → implement → test → commit → flip passes:true
         if same feature fails 2 attempts → HALT_HUMAN
3. QA          (one-shot)        → qa_report.json
4. TERMINATE if qa.criticals == []
   ELSE flip cited features to passes:false; goto step 2
   HALT if qa_cycle_count >= 2 or wall-clock cap hit
```

## Termination rubric

The run is DONE when:

```
all(f.passes == true for f in feature_list)
AND qa_report.verdict == "pass"
AND qa_report.criticals == []
```

Hard caps (orchestrator-enforced, no agent can override):

- 2 attempts per feature
- 2 QA cycles total
- Wall-clock budget (default: 8 hours)
- Dollar budget (default: $100)

When a cap fires the orchestrator writes `HALT.md` explaining why and exits.

## Directory layout

```
my-project/
├── .codex/
│   ├── config.toml
│   ├── agents/
│   │   ├── initializer.toml
│   │   ├── coding_agent.toml
│   │   └── qa_agent.toml
│   └── skills/
│       ├── tdd/SKILL.md
│       └── diagnose/SKILL.md
├── .harness/prompts/
│   ├── initializer.md
│   ├── coding.md
│   └── qa.md
├── .harness/harness.py
├── AGENTS.md                          ← project-wide standing instructions
└── .harness/                          ← agent's external memory
    ├── project_spec.md
    ├── CONTEXT.md
    ├── feature_list.json
    ├── claude-progress.txt
    ├── qa_report.json
    ├── HALT.md (if halted)
    └── runs/<timestamp>/              ← full transcripts per phase
```

## Quickstart

```bash
# 1. Install Codex CLI
curl -fsSL https://codex.openai.com/install.sh | sh

# 2. Set API key
export OPENAI_API_KEY='...'

# 3. Clone this harness into a new project directory
cp -r harness/ my-project/
cd my-project

# 4. Run grill-with-docs outside this loop until it writes:
#    .harness/project_spec.md, .harness/CONTEXT.md, and .harness/APPROVED

# 5. Run the autonomous loop
python3 .harness/harness.py
```

The harness refuses to start until the external grill handoff files exist. After that, it starts at the initializer phase and runs autonomously.

## Why Codex CLI specifically

This harness was originally researched against Claude Agent SDK (which is what all the Anthropic posts describe). We ported it to Codex CLI because:

- `codex exec` is a proper headless mode with JSONL streaming and exit codes.
- `spawn_agents_on_csv` is built-in CSV fan-out — exactly the feature-list-driven coding loop.
- Custom agents are TOML files with per-agent sandbox and model — clean separation of QA's read-only role from coding's write access.
- SKILL.md format is cross-vendor, so Matt Pocock's skills drop in unchanged.

The harness logic is portable. The orchestrator's only Codex-specific dependency is the `codex exec` command-line interface. If you later want to run it on Claude Agent SDK or another harness, you'd swap one function (`_run_agent` in `harness.py`) and adjust the agent definition files. Everything else — the state machine, the prompts, the file contracts — is harness-agnostic.

## What this does NOT do

- It does not bypass the model's limits. A model that can't build a feature won't build it just because there's a harness around it.
- It does not guarantee bug-free output. The QA agent is the best general-purpose check we have, but it has blind spots (especially in subjective areas, deeply nested features, and anything requiring real domain expertise).
- It does not replace human review. Always read the diff before merging.
- It does not handle external services (auth, payments, third-party APIs) without explicit configuration in the spec.

## Cost expectations

A representative run for a 50-feature web app: 3-6 hours, $40-$120 in API costs. Cost scales roughly linearly with feature count. The biggest cost lever is the per-feature attempt cap — keeping it at 3 prevents one stubborn feature from consuming the budget.
