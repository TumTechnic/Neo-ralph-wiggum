#!/usr/bin/env python3
"""Antigravity Stop hook for Neo ralph-wiggum.

Reads Antigravity Stop hook JSON on stdin and writes Stop hook decision JSON on stdout:
- {"decision": "continue", "reason": "..."} to keep iterating
- {"decision": "stop"} to allow the agent to finish cleanly
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from ralph_state import (
    DEFAULT_VERIFY_TIMEOUT,
    MAX_VERIFY_TIMEOUT,
    TERMINAL_STOP_REASONS,
    configure_utf8_stdio,
    load_state,
    resolve_state_path,
    save_state,
    utc_now_iso,
)

PROMISE_TAG_RE = re.compile(r"<promise>(.*?)</promise>", re.DOTALL | re.IGNORECASE)
MAX_VERIFY_OUTPUT_CHARS = 2000


def _normalize_whitespace(text: str) -> str:
    return " ".join(text.split())


def _extract_text_from_blocks(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(parts)
    return ""


def _lookup_full_transcript_content(
    transcript_path: Path, step_index: Any
) -> Optional[str]:
    """If Antigravity compact transcript truncated `content`, read full line from transcript_full.jsonl."""
    if step_index is None:
        return None
    full_path = transcript_path.with_name("transcript_full.jsonl")
    if not full_path.is_file():
        return None
    try:
        with full_path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if (
                    isinstance(entry, dict)
                    and entry.get("step_index") == step_index
                    and entry.get("source") == "MODEL"
                    and entry.get("type") == "PLANNER_RESPONSE"
                ):
                    text = _extract_text_from_blocks(entry.get("content"))
                    if text:
                        return text
    except OSError:
        return None
    return None


def extract_last_assistant_text(transcript_path_str: str) -> str:
    """Extract the most recent visible model/assistant text from a JSONL transcript.

    Supports both:
    - Antigravity transcript.jsonl (source == "MODEL", type == "PLANNER_RESPONSE", field "content";
      with automatic fallback to transcript_full.jsonl when "content" is in truncated_fields).
    - Standard chat JSONL (role == "assistant" or message.role == "assistant").

    Explicitly ignores `thinking`, `tool_calls`, `USER_INPUT`, and `SYSTEM_MESSAGE`.
    """
    if not transcript_path_str:
        return ""
    transcript_path = Path(transcript_path_str)
    if not transcript_path.is_file():
        return ""

    last_text = ""
    last_truncated_step: Any = None
    try:
        with transcript_path.open("r", encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(entry, dict):
                    continue

                # Format 1: Antigravity native transcript.jsonl
                if entry.get("source") == "MODEL" and entry.get("type") == "PLANNER_RESPONSE":
                    text = _extract_text_from_blocks(entry.get("content"))
                    if text.strip():
                        last_text = text
                        truncated = entry.get("truncated_fields") or []
                        if isinstance(truncated, list) and "content" in truncated:
                            last_truncated_step = entry.get("step_index")
                        else:
                            last_truncated_step = None
                    continue

                # Format 2: Generic / Claude / OpenAI JSONL
                role = entry.get("role")
                msg = entry.get("message")
                if role == "assistant" or (isinstance(msg, dict) and msg.get("role") == "assistant"):
                    content = entry.get("content") if role == "assistant" else msg.get("content")
                    text = _extract_text_from_blocks(content)
                    if text.strip():
                        last_text = text
                        last_truncated_step = None
    except OSError:
        return ""

    if last_truncated_step is not None:
        full_text = _lookup_full_transcript_content(transcript_path, last_truncated_step)
        if full_text:
            return full_text
    return last_text


def has_matching_promise(text: str, expected_promise: str) -> bool:
    if not text or not expected_promise:
        return False
    expected_norm = _normalize_whitespace(expected_promise)
    for match in PROMISE_TAG_RE.findall(text):
        if _normalize_whitespace(match) == expected_norm:
            return True
    return False


def run_verification_command(
    command: str, cwd: str, timeout_seconds: int
) -> tuple[bool, int, str]:
    """Execute the verification command in `cwd` and return (passed, exit_code, combined_output)."""
    timeout = max(1, min(int(timeout_seconds), MAX_VERIFY_TIMEOUT))
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=cwd or None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        parts: list[str] = []
        if proc.stdout:
            parts.append(proc.stdout.strip())
        if proc.stderr:
            parts.append(proc.stderr.strip())
        combined = "\n".join(p for p in parts if p)
        if len(combined) > MAX_VERIFY_OUTPUT_CHARS:
            combined = "...(truncated)...\n" + combined[-MAX_VERIFY_OUTPUT_CHARS:]
        return proc.returncode == 0, proc.returncode, combined
    except subprocess.TimeoutExpired as exc:
        out_parts: list[str] = []
        for raw in (exc.stdout, exc.stderr):
            if isinstance(raw, bytes):
                out_parts.append(raw.decode("utf-8", errors="replace").strip())
            elif isinstance(raw, str) and raw.strip():
                out_parts.append(raw.strip())
        combined = f"Verification command timed out after {timeout}s."
        if out_parts:
            tail = "\n".join(p for p in out_parts if p)[-MAX_VERIFY_OUTPUT_CHARS:]
            combined = f"{combined}\n{tail}"
        return False, 124, combined
    except Exception as exc:
        return False, 1, f"Verification command failed to launch: {exc}"


def _deactivate_state(
    state_path: Path, state: dict[str, Any], stopped_reason: str
) -> None:
    state["active"] = False
    state["stopped_reason"] = stopped_reason
    state["stopped_at"] = utc_now_iso()
    state["updated_at"] = utc_now_iso()
    try:
        save_state(state_path, state)
    except OSError:
        pass


def _resolve_workspace(hook_input: dict[str, Any]) -> str:
    cwd = hook_input.get("cwd")
    if isinstance(cwd, str) and cwd.strip():
        return cwd.strip()
    workspace_paths = hook_input.get("workspacePaths")
    if isinstance(workspace_paths, list):
        for p in workspace_paths:
            if isinstance(p, str) and p.strip():
                return p.strip()
    return str(Path.cwd())


def _build_continue_reason(
    state: dict[str, Any],
    next_iteration: int,
    max_iterations: int,
    gate_feedback: str,
) -> str:
    prompt = str(state.get("prompt", "")).strip()
    promise = (state.get("promise") or "").strip()
    verify = (state.get("verify") or "").strip()

    sections = [
        f"[Neo ralph-wiggum | Iteration {next_iteration}/{max_iterations}]",
        gate_feedback,
        "",
        "Continue working on the task:",
        prompt,
    ]
    rules: list[str] = []
    if promise:
        rules.append(
            f"- Output <promise>{promise}</promise> ONLY when the goal is genuinely achieved."
        )
    if verify:
        rules.append(
            f"- Verification gate `{verify}` MUST exit with code 0 before stopping."
        )
    if rules:
        sections.extend(["", "Exit requirements:", *rules])
    return "\n".join(sections)


def evaluate_stop_hook(hook_input: dict[str, Any]) -> dict[str, Any]:
    """Evaluate Antigravity Stop hook input and return Stop hook output dict."""
    termination_reason = str(hook_input.get("terminationReason") or "").strip()
    conversation_id = str(hook_input.get("conversationId") or "").strip()
    transcript_path = str(hook_input.get("transcriptPath") or "").strip()
    continuation_active = bool(hook_input.get("continuationActive", False))
    raw_exec_num = hook_input.get("executionNum", 0)
    execution_num = raw_exec_num if isinstance(raw_exec_num, int) and not isinstance(raw_exec_num, bool) else 0

    workspace = _resolve_workspace(hook_input)
    state_path = resolve_state_path(
        workspace=workspace,
        conversation_id=conversation_id or None,
        prefer_existing=True,
    )
    state = load_state(state_path)

    # Hard safety gate: NEVER loop on terminal/error/canceled reasons.
    if termination_reason in TERMINAL_STOP_REASONS:
        if state is not None and state.get("active"):
            state_conv = str(state.get("conversation_id") or "").strip()
            if not state_conv or not conversation_id or state_conv == conversation_id:
                _deactivate_state(state_path, state, f"termination:{termination_reason}")
        return {"decision": "stop"}

    if state is None or not state.get("active"):
        return {"decision": "stop"}

    # Per-conversation isolation.
    state_conv = str(state.get("conversation_id") or "").strip()
    if state_conv and conversation_id and state_conv != conversation_id:
        return {"decision": "stop"}
    if not state_conv and conversation_id:
        state["conversation_id"] = conversation_id

    # Validate required state fields.
    iteration = state.get("iteration")
    max_iterations = state.get("max_iterations")
    prompt = state.get("prompt")
    if (
        not isinstance(iteration, int)
        or isinstance(iteration, bool)
        or iteration < 1
        or not isinstance(max_iterations, int)
        or isinstance(max_iterations, bool)
        or max_iterations < 1
        or not isinstance(prompt, str)
        or not prompt.strip()
    ):
        _deactivate_state(state_path, state, "corrupted_state")
        return {"decision": "stop"}

    state["last_execution_num"] = execution_num
    state["continuation_active"] = continuation_active

    # Always enforce max_iterations cap (and executionNum guard for runaway continuation loops).
    if iteration >= max_iterations:
        _deactivate_state(state_path, state, "max_iterations_reached")
        return {"decision": "stop"}

    if execution_num >= max_iterations:
        _deactivate_state(state_path, state, "execution_limit_reached")
        return {"decision": "stop"}

    expected_promise = str(state.get("promise") or "").strip()
    verify_cmd = str(state.get("verify") or "").strip()
    verify_timeout = state.get("verify_timeout")
    if not isinstance(verify_timeout, int) or isinstance(verify_timeout, bool) or verify_timeout < 1:
        verify_timeout = DEFAULT_VERIFY_TIMEOUT

    # Gate 1: Completion promise detection.
    promise_met = False
    if expected_promise:
        last_text = extract_last_assistant_text(transcript_path)
        promise_met = has_matching_promise(last_text, expected_promise)
        if not promise_met:
            next_iteration = iteration + 1
            state["iteration"] = next_iteration
            state["updated_at"] = utc_now_iso()
            save_state(state_path, state)
            feedback = (
                f"Completion promise <promise>{expected_promise}</promise> was not found "
                "in your last response. Keep iterating on your existing workspace changes."
            )
            return {
                "decision": "continue",
                "reason": _build_continue_reason(state, next_iteration, max_iterations, feedback),
            }

    # Gate 2: Real verification command gating.
    if verify_cmd:
        verify_cwd = str(state.get("workspace") or workspace)
        passed, exit_code, output = run_verification_command(
            verify_cmd, cwd=verify_cwd, timeout_seconds=verify_timeout
        )
        state["last_verify_exit_code"] = exit_code
        state["last_verify_output"] = output
        if not passed:
            next_iteration = iteration + 1
            state["iteration"] = next_iteration
            state["updated_at"] = utc_now_iso()
            save_state(state_path, state)
            prefix = (
                f"Completion promise <promise>{expected_promise}</promise> was detected, "
                f"but verification gate `{verify_cmd}` FAILED (exit code {exit_code}). "
                "Do not stop until verification passes."
                if promise_met
                else f"Verification gate `{verify_cmd}` FAILED (exit code {exit_code}). "
                "Inspect the failure output, fix the issue, and re-verify."
            )
            feedback = f"{prefix}\n\nVerification output:\n{output}" if output else prefix
            return {
                "decision": "continue",
                "reason": _build_continue_reason(state, next_iteration, max_iterations, feedback),
            }

    # All configured gates passed -> allow stop!
    if expected_promise and verify_cmd:
        _deactivate_state(state_path, state, "promise_and_verify_passed")
        return {"decision": "stop"}
    if expected_promise:
        _deactivate_state(state_path, state, "promise_met")
        return {"decision": "stop"}
    if verify_cmd:
        _deactivate_state(state_path, state, "verify_passed")
        return {"decision": "stop"}

    # Neither promise nor verify configured: continue until max_iterations.
    next_iteration = iteration + 1
    state["iteration"] = next_iteration
    state["updated_at"] = utc_now_iso()
    save_state(state_path, state)
    feedback = "Continuing iterative loop (no promise or verification gate configured; capped by max_iterations)."
    return {
        "decision": "continue",
        "reason": _build_continue_reason(state, next_iteration, max_iterations, feedback),
    }


def main() -> int:
    configure_utf8_stdio()
    raw = sys.stdin.read()
    if not raw or not raw.strip():
        print(json.dumps({"decision": "stop"}))
        return 0
    try:
        hook_input = json.loads(raw)
        if not isinstance(hook_input, dict):
            print(json.dumps({"decision": "stop"}))
            return 0
    except json.JSONDecodeError:
        print(json.dumps({"decision": "stop"}))
        return 0

    result = evaluate_stop_hook(hook_input)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
