#!/usr/bin/env python3
"""CLI controller for Neo ralph-wiggum autonomous iterative loops."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

# Allow running directly as `python scripts/ralph_ctl.py`
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from ralph_state import (
    DEFAULT_MAX_ITERATIONS,
    DEFAULT_VERIFY_TIMEOUT,
    MAX_VERIFY_TIMEOUT,
    configure_utf8_stdio,
    delete_state,
    load_state,
    resolve_state_path,
    save_state,
    utc_now_iso,
)


def _positive_int(value: str) -> int:
    try:
        num = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Expected an integer, got: {value!r}") from exc
    if num < 1:
        raise argparse.ArgumentTypeError(f"Must be >= 1, got: {num}")
    return num


def _verify_timeout_int(value: str) -> int:
    num = _positive_int(value)
    if num > MAX_VERIFY_TIMEOUT:
        raise argparse.ArgumentTypeError(
            f"--verify-timeout must be <= {MAX_VERIFY_TIMEOUT}s (Stop hook timeout is 60s), got: {num}"
        )
    return num


def _emit(payload: dict[str, Any], human_text: str, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(human_text)


def cmd_start(args: argparse.Namespace) -> int:
    prompt = args.prompt.strip()
    if not prompt:
        print("Error: --prompt must not be empty.", file=sys.stderr)
        return 2

    workspace = str(Path(args.workspace).resolve()) if args.workspace else str(Path.cwd().resolve())
    conv_id = (args.conversation_id or os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "")).strip()
    state_path = resolve_state_path(
        workspace=workspace,
        conversation_id=conv_id if args.use_plugin_data else None,
        prefer_existing=False,
    )
    if args.use_plugin_data and conv_id:
        state_path = resolve_state_path(workspace=None, conversation_id=conv_id, prefer_existing=False)

    promise = (args.promise or "").strip() or None
    verify = (args.verify or "").strip() or None

    state: dict[str, Any] = {
        "schema_version": 1,
        "active": True,
        "prompt": prompt,
        "iteration": 1,
        "max_iterations": args.max_iterations,
        "promise": promise,
        "verify": verify,
        "verify_timeout": args.verify_timeout,
        "workspace": workspace,
        "conversation_id": conv_id,
        "started_at": utc_now_iso(),
        "updated_at": utc_now_iso(),
        "stopped_at": None,
        "stopped_reason": None,
        "last_execution_num": 0,
        "continuation_active": False,
        "last_verify_exit_code": None,
        "last_verify_output": None,
    }
    save_state(state_path, state)

    lines = [
        "Neo ralph-wiggum loop started.",
        f"  State file     : {state_path}",
        f"  Workspace      : {workspace}",
        f"  Iteration      : 1/{args.max_iterations}",
        f"  Promise        : {promise if promise else '(none)'}",
        f"  Verify command : {verify if verify else '(none)'}",
    ]
    if conv_id:
        lines.append(f"  Conversation   : {conv_id}")
    if promise:
        lines.append(
            f"  Completion rule: Output <promise>{promise}</promise> ONLY when truly complete."
        )
    if verify:
        lines.append(
            f"  Gate rule      : Stop hook will run `{verify}` (timeout {args.verify_timeout}s) before allowing stop."
        )

    _emit(
        {"ok": True, "action": "start", "state_path": str(state_path), "state": state},
        "\n".join(lines),
        args.json,
    )
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    workspace = str(Path(args.workspace).resolve()) if args.workspace else str(Path.cwd().resolve())
    conv_id = (args.conversation_id or os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "")).strip()
    state_path = resolve_state_path(
        workspace=workspace,
        conversation_id=conv_id or None,
        prefer_existing=True,
    )
    state = load_state(state_path)

    if state is None:
        _emit(
            {
                "ok": True,
                "action": "status",
                "exists": False,
                "active": False,
                "state_path": str(state_path),
            },
            f"No Ralph loop state found ({state_path}).",
            args.json,
        )
        return 0

    active = bool(state.get("active"))
    status_label = "ACTIVE" if active else "INACTIVE"
    lines = [
        f"Neo ralph-wiggum status: {status_label}",
        f"  State file     : {state_path}",
        f"  Workspace      : {state.get('workspace', workspace)}",
        f"  Iteration      : {state.get('iteration')}/{state.get('max_iterations')}",
        f"  Promise        : {state.get('promise') or '(none)'}",
        f"  Verify command : {state.get('verify') or '(none)'}",
        f"  Started at     : {state.get('started_at')}",
    ]
    if state.get("conversation_id"):
        lines.append(f"  Conversation   : {state['conversation_id']}")
    if state.get("stopped_reason"):
        lines.append(f"  Stopped reason : {state['stopped_reason']}")
    if state.get("last_verify_exit_code") is not None:
        lines.append(f"  Last verify rc : {state['last_verify_exit_code']}")
    lines.append(f"  Prompt         : {state.get('prompt', '')}")

    _emit(
        {
            "ok": True,
            "action": "status",
            "exists": True,
            "active": active,
            "state_path": str(state_path),
            "state": state,
        },
        "\n".join(lines),
        args.json,
    )
    return 0


def cmd_cancel(args: argparse.Namespace) -> int:
    workspace = str(Path(args.workspace).resolve()) if args.workspace else str(Path.cwd().resolve())
    conv_id = (args.conversation_id or os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "")).strip()
    state_path = resolve_state_path(
        workspace=workspace,
        conversation_id=conv_id or None,
        prefer_existing=True,
    )
    state = load_state(state_path)

    if state is None:
        _emit(
            {
                "ok": True,
                "action": "cancel",
                "cancelled": False,
                "state_path": str(state_path),
                "message": "No active Ralph loop found.",
            },
            "No active Ralph loop found.",
            args.json,
        )
        return 0

    was_active = bool(state.get("active"))
    iteration = state.get("iteration", 0)
    max_iterations = state.get("max_iterations", 0)
    delete_state(state_path)

    if was_active:
        msg = f"Cancelled Ralph loop (was at iteration {iteration}/{max_iterations})."
    else:
        msg = f"Removed inactive Ralph loop state (stopped reason: {state.get('stopped_reason')})."

    _emit(
        {
            "ok": True,
            "action": "cancel",
            "cancelled": was_active,
            "iteration": iteration,
            "max_iterations": max_iterations,
            "state_path": str(state_path),
            "message": msg,
        },
        msg,
        args.json,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ralph_ctl.py",
        description="Neo ralph-wiggum controller for Antigravity autonomous iterative loops.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_start = sub.add_parser("start", help="Start a new Ralph loop.")
    p_start.add_argument("--prompt", required=True, help="Task prompt repeated on each iteration.")
    p_start.add_argument(
        "--max-iterations",
        type=_positive_int,
        default=DEFAULT_MAX_ITERATIONS,
        help=f"Maximum iterations before auto-stop (default: {DEFAULT_MAX_ITERATIONS}, must be >= 1).",
    )
    p_start.add_argument(
        "--promise",
        "--completion-promise",
        dest="promise",
        default=None,
        help="Completion promise phrase expected inside <promise>...</promise>.",
    )
    p_start.add_argument(
        "--verify",
        default=None,
        help="Optional shell command that must exit 0 before the loop is allowed to stop.",
    )
    p_start.add_argument(
        "--verify-timeout",
        type=_verify_timeout_int,
        default=DEFAULT_VERIFY_TIMEOUT,
        help=f"Verification command timeout in seconds (default: {DEFAULT_VERIFY_TIMEOUT}, max: {MAX_VERIFY_TIMEOUT}).",
    )
    p_start.add_argument("--workspace", default=None, help="Workspace directory (defaults to CWD).")
    p_start.add_argument(
        "--conversation-id",
        default=None,
        help="Optional Antigravity conversationId to isolate this loop.",
    )
    p_start.add_argument(
        "--use-plugin-data",
        action="store_true",
        help="Store state under PLUGIN_DATA instead of <workspace>/.agents/.ralph-state.json (requires PLUGIN_DATA and --conversation-id).",
    )
    p_start.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    p_start.set_defaults(func=cmd_start)

    p_status = sub.add_parser("status", help="Show active Ralph loop status.")
    p_status.add_argument("--workspace", default=None, help="Workspace directory (defaults to CWD).")
    p_status.add_argument("--conversation-id", default=None, help="Optional conversationId.")
    p_status.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    p_status.set_defaults(func=cmd_status)

    p_cancel = sub.add_parser("cancel", help="Cancel and clear the active Ralph loop.")
    p_cancel.add_argument("--workspace", default=None, help="Workspace directory (defaults to CWD).")
    p_cancel.add_argument("--conversation-id", default=None, help="Optional conversationId.")
    p_cancel.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    p_cancel.set_defaults(func=cmd_cancel)

    return parser


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
