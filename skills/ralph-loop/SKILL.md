---
name: ralph-loop
description: Start and manage an autonomous iterative Ralph Wiggum development loop with Antigravity Stop-hook verification gates (`--verify`), completion-promise detection (`--promise`), and strict iteration limits (`--max-iterations`). Use when the user asks to start a Ralph loop, iterate until tests pass, or check Ralph loop status.
---

# Neo ralph-wiggum — Autonomous Iterative Loop

`Neo ralph-wiggum` runs a self-referential iterative development loop inside your current Antigravity session using a native cross-platform Python `Stop` hook.

Unlike prompt-only loops, Neo ralph-wiggum supports **real verification command gating** (`--verify`) alongside `<promise>...</promise>` detection and an always-enforced `--max-iterations` safety cap.

## Locating the Controller Script

This skill lives at `<plugin-root>/skills/ralph-loop/SKILL.md`.
The controller script is at `<plugin-root>/scripts/ralph_ctl.py` (two directories up from this skill file, then `scripts/ralph_ctl.py`).

## Starting a Loop

Run `ralph_ctl.py start` targeting the user's active workspace:

```bash
python "<plugin-root>/scripts/ralph_ctl.py" start \
  --prompt "<clear task description with objective completion criteria>" \
  --max-iterations 10 \
  --promise "DONE" \
  --verify "pytest" \
  --workspace "<workspace-path>"
```

### Options

- `--prompt` (required): The task prompt fed back to you on each iteration.
- `--max-iterations <N>` (default: `10`, must be `>= 1`): Hard iteration ceiling so the loop can never run forever.
- `--promise <TEXT>` (optional, alias `--completion-promise`): Exact phrase expected inside `<promise>TEXT</promise>` in your final response.
- `--verify <CMD>` (optional, **strongly recommended**): Shell command run by the `Stop` hook in the workspace directory (e.g., `pytest`, `npm test`, `cargo test`, `python -m unittest`). The agent CANNOT stop until this command exits with code `0`.
- `--verify-timeout <SECONDS>` (default: `45`, max: `55`): Timeout for the verification command.
- `--workspace <PATH>` (optional, defaults to current working directory): Workspace where `.agents/.ralph-state.json` is stored and where `--verify` runs.

## Checking Status

```bash
python "<plugin-root>/scripts/ralph_ctl.py" status --workspace "<workspace-path>"
```

## Cancelling a Loop

Use the `cancel-ralph` skill or run:

```bash
python "<plugin-root>/scripts/ralph_ctl.py" cancel --workspace "<workspace-path>"
```

## Operating Rules

1. **Start the loop first, then begin iteration 1 immediately** in the same turn so your work starts right away.
2. **Prefer `--verify` whenever automated verification exists** (unit tests, typechecks, linters, build commands). This prevents false-positive exits.
3. **Never lie with a `<promise>` tag.** Output `<promise>...</promise>` ONLY when the condition is completely and genuinely true. If `--verify` is also set, the `Stop` hook will verify your claim by running the command and reject false positives automatically.
4. **Keep prompts concrete.** Include objective acceptance criteria and what to verify on each pass.
5. **Respect safety stops.** If the user cancels (`USER_CANCELED`), an error occurs (`ERROR`), or an Antigravity limit (`MAX_INVOCATIONS`, `MAX_FORCED_INVOCATIONS`, `MAX_TOKEN_BUDGET_EXCEEDED`) triggers, the `Stop` hook automatically terminates the loop and will not force continuation.
