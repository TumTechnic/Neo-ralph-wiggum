---
name: cancel-ralph
description: Cancel an active Neo ralph-wiggum autonomous iterative loop in the current workspace and report which iteration it stopped on. Use when the user asks to cancel, stop, or clear a Ralph loop.
---

# Cancel Neo ralph-wiggum Loop

This skill lives at `<plugin-root>/skills/cancel-ralph/SKILL.md`.
The controller script is at `<plugin-root>/scripts/ralph_ctl.py`.

## Steps

1. Run the controller's `cancel` subcommand for the active workspace:

```bash
python "<plugin-root>/scripts/ralph_ctl.py" cancel --workspace "<workspace-path>"
```

2. Report the output directly to the user:
   - If a loop was active, confirm it was cancelled and state the iteration it was on (e.g., `Cancelled Ralph loop (was at iteration 4/10).`).
   - If no loop was active, tell the user that no active Ralph loop was found.
