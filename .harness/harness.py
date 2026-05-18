#!/usr/bin/env python3
"""
Autonomous Build Harness — Orchestrator

State machine that drives the three-agent autonomous loop. All state lives on disk in
`.harness/`. Crashes resume cleanly by re-reading state files.

The orchestrator's job is narrow:
  1. Run each agent as a `codex exec` subprocess in non-interactive mode.
  2. After each subprocess, re-read the state files and decide the next step.
  3. Enforce hard caps (per-feature attempts, QA cycles, wall-clock, dollar).
  4. Halt cleanly when done, capped out, or unrecoverable.

It does NOT make any model decisions. It does NOT generate any prompts at
runtime beyond simple template interpolation. It does NOT inspect agent
outputs except for the explicit DONE markers each agent prints.

Run:
    python orchestrator/harness.py
    python orchestrator/harness.py --resume  # continue an interrupted run

Requirements:
    - Codex CLI installed: `codex --version` must work.
    - OPENAI_API_KEY in the environment.
    - Grill phase already completed outside this loop:
      `.harness/project_spec.md` and `.harness/APPROVED` exist.
      `CONTEXT.md` and `docs/adr/` may live at the repo root; the harness mirrors them into `.harness/`.
    - This script run from the project root (where .codex/ lives).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# -----------------------------------------------------------------------------
# Configuration & constants
# -----------------------------------------------------------------------------

DEFAULT_MAX_ATTEMPTS_PER_FEATURE = 2
DEFAULT_MAX_QA_CYCLES = 2
DEFAULT_WALL_CLOCK_HOURS = 8.0
DEFAULT_DOLLAR_BUDGET = 100.0

HARNESS_DIR = Path(".harness")
SPEC_FILE = HARNESS_DIR / "project_spec.md"
CONTEXT_FILE = HARNESS_DIR / "CONTEXT.md"
APPROVED_FILE = HARNESS_DIR / "APPROVED"
FEATURES_FILE = HARNESS_DIR / "feature_list.json"
PROGRESS_FILE = HARNESS_DIR / "claude-progress.txt"
QA_REPORT = HARNESS_DIR / "qa_report.json"
HALT_FILE = HARNESS_DIR / "HALT.md"
STATE_FILE = HARNESS_DIR / "orchestrator_state.json"
RUNS_DIR = HARNESS_DIR / "runs"
SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_CONTEXT_FILE = Path("CONTEXT.md")
ROOT_ADR_DIR = Path("docs/adr")
HARNESS_ADR_DIR = HARNESS_DIR / "docs" / "adr"
ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")

def _first_existing_path(*candidates: Path) -> Path:
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


PROMPT_INITIALIZER = _first_existing_path(
    SCRIPT_DIR / "prompts" / "initializer.md",
    SCRIPT_DIR / "initializer.md",
    HARNESS_DIR / "prompts" / "initializer.md",
)
PROMPT_CODING = _first_existing_path(
    SCRIPT_DIR / "prompts" / "coding.md",
    SCRIPT_DIR / "coding.md",
    HARNESS_DIR / "prompts" / "coding.md",
)
PROMPT_QA = _first_existing_path(
    SCRIPT_DIR / "prompts" / "qa.md",
    SCRIPT_DIR / "qa.md",
    HARNESS_DIR / "prompts" / "qa.md",
)
AGENT_CONFIG_DIRS = [
    SCRIPT_DIR / "agents",
    Path(".codex/agents"),
    HARNESS_DIR / "agents",
    SCRIPT_DIR,
]


# -----------------------------------------------------------------------------
# State
# -----------------------------------------------------------------------------


@dataclass
class OrchestratorState:
    """Persisted to disk so crashes resume cleanly."""

    started_at: str
    user_prompt: str
    phase: str = "initializer"  # initializer | coding | qa | done | halted
    qa_cycle: int = 0
    total_subprocess_runs: int = 0
    halted_reason: Optional[str] = None

    # Caps — copied from CLI flags at start, then persisted
    max_attempts_per_feature: int = DEFAULT_MAX_ATTEMPTS_PER_FEATURE
    max_qa_cycles: int = DEFAULT_MAX_QA_CYCLES
    wall_clock_hours: float = DEFAULT_WALL_CLOCK_HOURS
    dollar_budget: float = DEFAULT_DOLLAR_BUDGET

    # Rough running tally; the real cost comes from your OpenAI dashboard
    estimated_cost_usd: float = 0.0

    def save(self) -> None:
        STATE_FILE.write_text(json.dumps(self.__dict__, indent=2))

    @classmethod
    def load(cls) -> "OrchestratorState":
        return cls(**json.loads(STATE_FILE.read_text()))

    def elapsed_hours(self) -> float:
        started = datetime.fromisoformat(self.started_at)
        now = datetime.now(timezone.utc)
        return (now - started).total_seconds() / 3600.0

    def caps_exceeded(self) -> Optional[str]:
        if self.elapsed_hours() > self.wall_clock_hours:
            return f"wall-clock cap of {self.wall_clock_hours}h exceeded"
        if self.estimated_cost_usd > self.dollar_budget:
            return f"dollar cap of ${self.dollar_budget} exceeded"
        if self.qa_cycle > self.max_qa_cycles:
            return f"QA cycle cap of {self.max_qa_cycles} exceeded"
        return None


# -----------------------------------------------------------------------------
# Codex subprocess driver
# -----------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_codex_available() -> None:
    if shutil.which("codex") is None:
        sys.exit("ERROR: `codex` CLI not found in PATH. Install from https://codex.openai.com/install.sh")


def _agent_config_path(agent_name: str) -> Path:
    filename = f"{agent_name}.toml"
    for directory in AGENT_CONFIG_DIRS:
        candidate = directory / filename
        if candidate.exists():
            return candidate
    searched = ", ".join(str(directory / filename) for directory in AGENT_CONFIG_DIRS)
    sys.exit(f"ERROR: agent config not found for {agent_name}. Searched: {searched}")


def _developer_instructions(agent_name: str) -> str:
    config_path = _agent_config_path(agent_name)
    config_text = config_path.read_text()
    match = re.search(r'developer_instructions\s*=\s*"""(.*?)"""', config_text, re.DOTALL)
    if not match:
        sys.exit(f"ERROR: no developer_instructions block found in {config_path}")
    return match.group(1).strip()


def _agent_metadata(agent_name: str) -> dict[str, str]:
    config_path = _agent_config_path(agent_name)
    config_text = config_path.read_text()

    def field(name: str, default: str = "codex default") -> str:
        match = re.search(rf'^{re.escape(name)}\s*=\s*"([^"]*)"', config_text, re.MULTILINE)
        return match.group(1) if match else default

    return {
        "config_path": str(config_path),
        "model": field("model"),
        "reasoning": field("model_reasoning_effort"),
        "sandbox": field("sandbox_mode", "phase default"),
        "description": field("description", ""),
    }


def _compose_agent_prompt(agent_name: str, phase_prompt: str) -> str:
    return (
        f"# Harness Agent Role: {agent_name}\n\n"
        "Output rule: do not echo prompt files, agent TOML files, or long instruction blocks to the terminal. "
        "Print only high-level phase status, decisions, blockers, and final markers.\n\n"
        "Follow these role instructions for this run:\n\n"
        f"{_developer_instructions(agent_name)}\n\n"
        "---\n\n"
        "# Phase Prompt\n\n"
        f"{phase_prompt}"
    )


def _agent_reference_paths(agent_name: str) -> list[str]:
    references = {
        "initializer": [str(PROMPT_INITIALIZER)],
        "coding_agent": [".codex/skills/tdd/SKILL.md", ".codex/skills/diagnose/SKILL.md", str(PROMPT_CODING)],
        "qa_agent": [str(PROMPT_QA)],
    }
    return references.get(agent_name, [])


def _bootstrap_prompt(agent_name: str, prompt_path: Path) -> str:
    return (
        f"You are the harness agent `{agent_name}`.\n"
        f"Read `{prompt_path}` first without echoing it to the terminal, then follow it exactly.\n"
        "Keep terminal output compact: report phase start, key decisions, blockers, and required final markers only."
    )


def _strip_console_noise(line: str) -> str:
    return ANSI_ESCAPE_RE.sub("", line).strip()


def _should_surface_plain_line(line: str) -> bool:
    clean = _strip_console_noise(line)
    if not clean:
        return False

    prefixes = (
        "Phase:",
        "Phase start:",
        "Status:",
        "Decision:",
        "Key decision:",
        "Blocker:",
        "Question ",
        "Recommended answer:",
        "Spec locked.",
        "INITIALIZER_DONE",
        "FEATURE_DONE",
        "QA_DONE",
        "QA_PASS",
        "QA_FAIL",
        "features:",
        "feature:",
        "commit:",
        "verdict:",
    )
    if clean.startswith(prefixes):
        return True

    lowered = clean.lower()
    return (
        "error:" in lowered
        or "halted" in lowered
        or "blocked" in lowered
        or "done marker" in lowered
    )


def _surface_agent_line(agent_name: str, line: str) -> None:
    clean = _strip_console_noise(line)
    if not clean:
        return
    if len(clean) > 500:
        clean = f"{clean[:500]} ... [truncated; full output in transcript]"
    sys.stdout.write(f"  [{agent_name}] {clean}\n")


def _run_agent(
    agent_name: str,
    prompt_text: str,
    state: OrchestratorState,
    *,
    sandbox: str = "workspace-write",
) -> tuple[int, str, str]:
    """
    Run a Codex agent via `codex exec`. Returns (returncode, stdout, stderr).

    Agents run headless with --json and captured transcripts.
    """

    sandbox = os.environ.get("HARNESS_CODEX_SANDBOX", sandbox)
    state.total_subprocess_runs += 1
    run_id = f"{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{agent_name}"
    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    transcript = run_dir / "transcript.jsonl"
    stdout_log = run_dir / "stdout.txt"
    stderr_log = run_dir / "stderr.txt"

    agent_prompt = _compose_agent_prompt(agent_name, prompt_text)

    # Save the prompts for debugging
    (run_dir / "phase_prompt.md").write_text(prompt_text)
    prompt_file = run_dir / "prompt.md"
    prompt_file.write_text(agent_prompt)
    bootstrap_prompt = _bootstrap_prompt(agent_name, prompt_file)
    metadata = _agent_metadata(agent_name)

    cmd = [
        "codex",
        "exec",
        "--cd", str(Path.cwd()),
        "--sandbox", sandbox,
    ]

    if sandbox != "danger-full-access":
        cmd.append("--full-auto")
    cmd += ["--json", "--output-last-message", str(run_dir / "last_message.txt")]

    cmd += [bootstrap_prompt]

    print(f"\n--- [{_now_iso()}] launching {agent_name} (sandbox={sandbox}) ---")
    print(f"    model:        {metadata['model']}")
    print(f"    reasoning:    {metadata['reasoning']}")
    print(f"    agent_config: {metadata['config_path']}")
    for reference in _agent_reference_paths(agent_name):
        print(f"    reference:    {reference}")
    print(f"    phase_prompt: {run_dir / 'phase_prompt.md'}")
    print(f"    full_prompt:   {prompt_file}")
    print(f"    transcript:    {transcript}")

    # Headless: stream JSONL events into transcript, plain text to stdout_log
    with open(transcript, "w") as tfile, open(stdout_log, "w") as ofile, open(stderr_log, "w") as efile:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        # Stream both pipes
        assert proc.stdout is not None and proc.stderr is not None

        for line in proc.stdout:
            tfile.write(line)
            ofile.write(line)
            # Surface high-signal lines to console. Full raw output remains in
            # stdout.txt/transcript.jsonl for debugging.
            try:
                evt = json.loads(line)
                evt_type = evt.get("type")
                if evt_type == "event_msg":
                    payload = evt.get("payload") or {}
                    if payload.get("type") == "agent_message":
                        message = str(payload.get("message") or "")
                        for message_line in message.splitlines():
                            if _should_surface_plain_line(message_line):
                                _surface_agent_line(agent_name, message_line)
                elif evt_type in {"message", "tool_use", "error"}:
                    detail = ""
                    if evt_type == "error":
                        detail = f": {str(evt.get('message') or evt.get('error') or '')[:160]}"
                    elif evt_type == "tool_use":
                        detail = f": {evt.get('name') or evt.get('tool_name') or 'tool'}"
                    sys.stdout.write(f"  [{agent_name}] {evt.get('type')}{detail}\n")
            except json.JSONDecodeError:
                if _should_surface_plain_line(line):
                    _surface_agent_line(agent_name, line)
        for line in proc.stderr:
            efile.write(line)

        proc.wait()

    last_message = (run_dir / "last_message.txt").read_text() if (run_dir / "last_message.txt").exists() else ""
    return proc.returncode, last_message, stderr_log.read_text()


# -----------------------------------------------------------------------------
# Phase: INITIALIZER
# -----------------------------------------------------------------------------


def phase_initializer(state: OrchestratorState) -> None:
    print("\n========== PHASE: INITIALIZER ==========")

    if _feature_list_ready():
        print(f"  {FEATURES_FILE} already exists with initialized features; skipping initializer.")
        state.phase = "coding"
        state.save()
        return
    if FEATURES_FILE.exists():
        print(f"  {FEATURES_FILE} exists but has no initialized features; running initializer.")

    prompt = PROMPT_INITIALIZER.read_text()
    rc, last_msg, stderr = _run_agent("initializer", prompt, state)

    if rc != 0:
        _halt(state, f"initializer exited with code {rc}\nstderr: {stderr[-500:]}")
        return

    if not FEATURES_FILE.exists():
        _halt(state, "initializer did not produce feature_list.json")
        return

    if "INITIALIZER_DONE" not in last_msg:
        _halt(state, f"initializer did not print INITIALIZER_DONE marker. Last message:\n{last_msg[-500:]}")
        return

    features = json.loads(FEATURES_FILE.read_text())
    print(f"  Initializer wrote {len(features['features'])} features.")
    state.phase = "coding"
    state.save()


# -----------------------------------------------------------------------------
# Phase: CODING (per-feature loop)
# -----------------------------------------------------------------------------


def _load_features() -> dict:
    return json.loads(FEATURES_FILE.read_text())


def _feature_list_ready() -> bool:
    if not FEATURES_FILE.exists():
        return False
    try:
        features = _load_features()
    except (json.JSONDecodeError, OSError):
        return False
    return isinstance(features.get("features"), list) and len(features["features"]) > 0


def _priority_rank(f: dict) -> tuple:
    pri = {"p0": 0, "p1": 1, "p2": 2}.get(f.get("priority", "p2"), 3)
    return (pri, f["id"])


def _next_failing_feature(features: dict, max_attempts: int) -> Optional[dict]:
    candidates = [f for f in features["features"] if not f.get("passes", False)]
    # Skip features that have exhausted attempts — those halt the run
    candidates = [f for f in candidates if f.get("attempts", 0) < max_attempts]
    if not candidates:
        return None
    candidates.sort(key=_priority_rank)
    return candidates[0]


def _features_at_attempt_cap(features: dict, max_attempts: int) -> list[dict]:
    return [f for f in features["features"]
            if not f.get("passes", False) and f.get("attempts", 0) >= max_attempts]


def phase_coding(state: OrchestratorState) -> None:
    print("\n========== PHASE: CODING ==========")

    while True:
        if not _feature_list_ready():
            state.phase = "initializer"
            state.save()
            print("  Feature list is missing or empty. Returning to initializer.")
            return

        cap = state.caps_exceeded()
        if cap:
            _halt(state, cap)
            return

        features = _load_features()
        capped = _features_at_attempt_cap(features, state.max_attempts_per_feature)
        if capped:
            ids = ", ".join(f["id"] for f in capped)
            _halt(state, f"features hit attempt cap of {state.max_attempts_per_feature}: {ids}")
            return

        feat = _next_failing_feature(features, state.max_attempts_per_feature)
        if feat is None:
            # All features pass (or all that haven't passed are capped, but
            # we'd have halted above). Move to QA.
            all_pass = all(f["passes"] for f in features["features"])
            if all_pass:
                print("  All features marked passing. Moving to QA.")
                state.phase = "qa"
                state.save()
                return
            # Defensive: shouldn't reach here
            _halt(state, "unreachable: no failing feature but not all passing")
            return

        attempt_num = feat.get("attempts", 0) + 1
        print(f"\n  Feature {feat['id']} attempt {attempt_num}/{state.max_attempts_per_feature}: {feat['description']}")

        # Build the per-feature prompt
        prior_notes = feat.get("last_error", "") or "(no prior attempts)"
        prompt = (PROMPT_CODING.read_text()
                  .replace("{FEATURE_ID}", feat["id"])
                  .replace("{FEATURE_JSON}", json.dumps(feat, indent=2))
                  .replace("{ATTEMPT_NUMBER}", str(attempt_num))
                  .replace("{MAX_ATTEMPTS}", str(state.max_attempts_per_feature))
                  .replace("{PRIOR_ATTEMPT_NOTES}", prior_notes))

        rc, last_msg, stderr = _run_agent("coding_agent", prompt, state)

        # We don't trust the agent's claim — we re-read feature_list.json
        # to confirm what actually changed on disk.
        features_after = _load_features()
        feat_after = next(f for f in features_after["features"] if f["id"] == feat["id"])

        if rc != 0:
            print(f"  Agent exited with code {rc}; treating as failed attempt.")
            # If attempts didn't get incremented (agent crashed), increment ourselves
            if feat_after.get("attempts", 0) == feat.get("attempts", 0):
                feat_after["attempts"] = feat.get("attempts", 0) + 1
                feat_after["last_attempt_at"] = _now_iso()
                feat_after["last_error"] = f"subprocess rc={rc}"
                FEATURES_FILE.write_text(json.dumps(features_after, indent=2))

        if feat_after.get("passes"):
            print(f"  ✓ Feature {feat['id']} marked passing.")
        else:
            print(f"  ✗ Feature {feat['id']} still failing after attempt {feat_after.get('attempts')}.")

        state.save()


# -----------------------------------------------------------------------------
# Phase: QA
# -----------------------------------------------------------------------------


def phase_qa(state: OrchestratorState) -> None:
    print("\n========== PHASE: QA ==========")

    state.qa_cycle += 1
    state.save()

    cap = state.caps_exceeded()
    if cap:
        _halt(state, cap)
        return

    prompt = (PROMPT_QA.read_text()
              .replace("{CYCLE_NUMBER}", str(state.qa_cycle))
              .replace("{MAX_CYCLES}", str(state.max_qa_cycles)))

    rc, last_msg, stderr = _run_agent("qa_agent", prompt, state, sandbox="read-only")

    if rc != 0:
        _halt(state, f"qa_agent exited with code {rc}\nstderr: {stderr[-500:]}")
        return

    if not QA_REPORT.exists():
        _halt(state, "qa_agent did not produce qa_report.json")
        return

    report = json.loads(QA_REPORT.read_text())
    criticals = len(report.get("criticals", []))
    minors = len(report.get("minors", []))
    verdict = report.get("verdict", "unknown")

    print(f"  QA cycle {state.qa_cycle}: verdict={verdict}, criticals={criticals}, minors={minors}")

    if verdict == "pass" and criticals == 0:
        # Strict termination rubric: all features pass + zero criticals
        features = _load_features()
        if all(f["passes"] for f in features["features"]):
            state.phase = "done"
            state.save()
            print("\n========== DONE ==========")
            print(f"All {len(features['features'])} features pass QA with zero criticals.")
            print(f"Total subprocess runs: {state.total_subprocess_runs}")
            print(f"Elapsed: {state.elapsed_hours():.2f}h")
            return
        else:
            _halt(state, "QA reported pass but feature_list still has unpassing features (logic bug)")
            return

    # QA found issues. The agent should have already flipped those features
    # back to passes:false; verify.
    features = _load_features()
    failing = sum(1 for f in features["features"] if not f["passes"])
    print(f"  {failing} features now marked failing; returning to coding phase.")

    state.phase = "coding"
    state.save()


# -----------------------------------------------------------------------------
# Halt
# -----------------------------------------------------------------------------


def _halt(state: OrchestratorState, reason: str) -> None:
    state.phase = "halted"
    state.halted_reason = reason
    state.save()
    HALT_FILE.write_text(
        f"# Halted at {_now_iso()}\n\n"
        f"**Reason:** {reason}\n\n"
        f"**Elapsed:** {state.elapsed_hours():.2f}h\n"
        f"**Subprocess runs:** {state.total_subprocess_runs}\n"
        f"**QA cycles completed:** {state.qa_cycle}\n"
        f"\n## Resume\n\n"
        f"Inspect `.harness/feature_list.json` and `.harness/qa_report.json` to see current state. "
        f"Adjust if needed, then `python orchestrator/harness.py --resume` to continue.\n"
    )
    print(f"\n========== HALTED ==========\n{reason}\nSee {HALT_FILE} for details.\n")


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------


def _read_initial_prompt(args: argparse.Namespace) -> str:
    if args.prompt:
        return args.prompt

    if args.prompt_file:
        prompt_path = Path(args.prompt_file)
        if not prompt_path.exists():
            sys.exit(f"ERROR: prompt file not found: {prompt_path}")
        if not prompt_path.is_file():
            sys.exit(f"ERROR: prompt path is not a file: {prompt_path}")
        prompt_text = prompt_path.read_text().strip()
        if not prompt_text:
            sys.exit(f"ERROR: prompt file is empty: {prompt_path}")
        return prompt_text

    return "manual grill-approved spec"


def _sync_external_grill_docs() -> None:
    if ROOT_CONTEXT_FILE.exists():
        if not CONTEXT_FILE.exists() or CONTEXT_FILE.read_text() != ROOT_CONTEXT_FILE.read_text():
            CONTEXT_FILE.write_text(ROOT_CONTEXT_FILE.read_text())

    if ROOT_ADR_DIR.exists():
        HARNESS_ADR_DIR.mkdir(parents=True, exist_ok=True)
        for adr in ROOT_ADR_DIR.glob("*.md"):
            target = HARNESS_ADR_DIR / adr.name
            if not target.exists() or target.read_text() != adr.read_text():
                target.write_text(adr.read_text())


def _ensure_grill_outputs_ready() -> None:
    _sync_external_grill_docs()
    missing = [
        str(path)
        for path in (SPEC_FILE, APPROVED_FILE)
        if not path.exists()
    ]
    if not CONTEXT_FILE.exists() and not ROOT_CONTEXT_FILE.exists():
        missing.append(f"{CONTEXT_FILE} or {ROOT_CONTEXT_FILE}")
    if missing:
        sys.exit(
            "ERROR: grill phase is external to this harness. "
            "Run grill-with-docs first and create the approved handoff files, then rerun the harness.\n"
            f"Missing: {', '.join(missing)}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous build harness orchestrator")
    prompt_group = parser.add_mutually_exclusive_group()
    prompt_group.add_argument("--prompt", help="Optional run label. The real build spec comes from .harness/project_spec.md.")
    prompt_group.add_argument("--prompt-file", help="Optional run label file. The real build spec comes from .harness/project_spec.md.")
    parser.add_argument("--resume", action="store_true", help="Resume from .harness/orchestrator_state.json")
    parser.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS_PER_FEATURE)
    parser.add_argument("--max-qa-cycles", type=int, default=DEFAULT_MAX_QA_CYCLES)
    parser.add_argument("--wall-clock-hours", type=float, default=DEFAULT_WALL_CLOCK_HOURS)
    parser.add_argument("--dollar-budget", type=float, default=DEFAULT_DOLLAR_BUDGET)
    args = parser.parse_args()

    _ensure_codex_available()

    HARNESS_DIR.mkdir(exist_ok=True)
    RUNS_DIR.mkdir(exist_ok=True)
    _ensure_grill_outputs_ready()

    if args.resume:
        if not STATE_FILE.exists():
            sys.exit("ERROR: no state file to resume from")
        state = OrchestratorState.load()
        if state.phase == "halted":
            # User has presumably addressed the halt reason; clear it.
            HALT_FILE.unlink(missing_ok=True)
            # Re-derive phase from disk state
            if not _feature_list_ready():
                state.phase = "initializer"
            else:
                features = _load_features()
                if all(f["passes"] for f in features["features"]):
                    state.phase = "qa"
                else:
                    state.phase = "coding"
            state.halted_reason = None
            state.save()
        elif state.phase not in {"initializer", "coding", "qa", "done"}:
            # Legacy state from older harness versions. Re-enter from disk state.
            state.phase = "initializer"
            state.save()
        print(f"Resuming at phase: {state.phase}")
    else:
        user_prompt = _read_initial_prompt(args)
        if STATE_FILE.exists():
            sys.exit("ERROR: state file exists. Use --resume or delete .harness/ to start over.")
        state = OrchestratorState(
            started_at=_now_iso(),
            user_prompt=user_prompt,
            max_attempts_per_feature=args.max_attempts,
            max_qa_cycles=args.max_qa_cycles,
            wall_clock_hours=args.wall_clock_hours,
            dollar_budget=args.dollar_budget,
        )
        state.save()

    # State machine
    while state.phase not in {"done", "halted"}:
        if state.phase == "initializer":
            phase_initializer(state)
        elif state.phase == "coding":
            phase_coding(state)
        elif state.phase == "qa":
            phase_qa(state)
        else:
            sys.exit(f"ERROR: unknown phase {state.phase}")

    sys.exit(0 if state.phase == "done" else 1)


if __name__ == "__main__":
    main()
