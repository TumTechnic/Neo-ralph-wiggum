#!/usr/bin/env python3
"""Shared state and UTF-8 utilities for Neo ralph-wiggum."""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional

STATE_REL_PATH = Path(".agents") / ".ralph-state.json"
DEFAULT_MAX_ITERATIONS = 10
DEFAULT_VERIFY_TIMEOUT = 45
MAX_VERIFY_TIMEOUT = 55

TERMINAL_STOP_REASONS = frozenset(
    {
        "USER_CANCELED",
        "ERROR",
        "MAX_INVOCATIONS",
        "MAX_FORCED_INVOCATIONS",
        "MAX_TOKEN_BUDGET_EXCEEDED",
        "TERMINAL_STEP_TYPE",
        "TERMINAL_CUSTOM_HOOK",
    }
)


def configure_utf8_stdio() -> None:
    """Ensure stdin/stdout/stderr use UTF-8 cleanly on Windows and Unix."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def utc_now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_id_filename(conversation_id: str) -> str:
    sanitized = re.sub(r"[^A-Za-z0-9._-]+", "_", conversation_id.strip())
    return sanitized or "default"


def workspace_state_path(workspace: str | Path) -> Path:
    return Path(workspace).resolve() / STATE_REL_PATH


def plugin_data_state_path(conversation_id: str) -> Optional[Path]:
    plugin_data = os.environ.get("PLUGIN_DATA", "").strip()
    if not plugin_data or not conversation_id.strip():
        return None
    return Path(plugin_data) / "loops" / f"{_safe_id_filename(conversation_id)}.json"


def resolve_state_path(
    workspace: Optional[str | Path] = None,
    conversation_id: Optional[str] = None,
    prefer_existing: bool = False,
) -> Path:
    """Resolve the state file path with per-conversation PLUGIN_DATA or workspace isolation."""
    conv_id = (conversation_id or "").strip()
    p_path = plugin_data_state_path(conv_id) if conv_id else None
    w_path = workspace_state_path(workspace) if workspace else None

    if prefer_existing:
        if p_path and p_path.is_file():
            return p_path
        if w_path and w_path.is_file():
            return w_path

    if w_path is not None:
        return w_path
    if p_path is not None:
        return p_path
    return workspace_state_path(Path.cwd())


def load_state(path: Path) -> Optional[dict[str, Any]]:
    if not path.is_file():
        return None
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            return None
        return data
    except Exception:
        return None


def save_state(path: Path, state: dict[str, Any]) -> None:
    """Atomically persist state JSON as UTF-8."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=".ralph-state.", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def delete_state(path: Path) -> bool:
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False
