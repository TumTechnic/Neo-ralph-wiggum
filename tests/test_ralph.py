#!/usr/bin/env python3
"""End-to-end tests for the Neo-ralph-wiggum Antigravity plugin."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
RALPH_CTL = PLUGIN_ROOT / "scripts" / "ralph_ctl.py"
RALPH_STOP_HOOK = PLUGIN_ROOT / "scripts" / "ralph_stop_hook.py"


def _clean_env(env: dict[str, str] | None = None) -> dict[str, str]:
    merged_env = os.environ.copy()
    merged_env.pop("ANTIGRAVITY_CONVERSATION_ID", None)
    merged_env.pop("PLUGIN_DATA", None)
    if env:
        merged_env.update(env)
    return merged_env


def run_ctl(
    args: list[str], env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RALPH_CTL), *args],
        cwd=str(PLUGIN_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_clean_env(env),
        check=False,
    )


def run_stop_hook(
    payload: dict, env: dict[str, str] | None = None
) -> tuple[subprocess.CompletedProcess[str], dict]:
    proc = subprocess.run(
        [sys.executable, str(RALPH_STOP_HOOK)],
        cwd=str(PLUGIN_ROOT),
        input=json.dumps(payload, ensure_ascii=False),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_clean_env(env),
        check=False,
    )
    output = json.loads(proc.stdout) if proc.stdout.strip() else {}
    return proc, output


def write_jsonl(path: Path, entries: list[dict]) -> None:
    lines = [json.dumps(entry, ensure_ascii=False) for entry in entries]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class TestPluginManifestAndHooks(unittest.TestCase):
    def test_plugin_json_only_allowed_keys(self) -> None:
        allowed = {
            "name",
            "displayName",
            "version",
            "description",
            "logo",
            "suggestedPrompts",
            "author",
            "homepage",
            "repository",
            "disabled",
        }
        data = json.loads((PLUGIN_ROOT / "plugin.json").read_text(encoding="utf-8"))
        self.assertTrue(set(data.keys()).issubset(allowed))
        self.assertEqual(data["name"], "neo-ralph-wiggum")
        self.assertEqual(data["displayName"], "Neo ralph-wiggum")
        self.assertEqual(data["version"], "1.0.0")
        self.assertTrue(data["disabled"])
        self.assertEqual(len(data["suggestedPrompts"]), 3)

    def test_hooks_json_stop_contract(self) -> None:
        data = json.loads((PLUGIN_ROOT / "hooks.json").read_text(encoding="utf-8"))
        self.assertIn("neo-ralph-loop", data)
        stop_handlers = data["neo-ralph-loop"]["Stop"]
        self.assertIsInstance(stop_handlers, list)
        self.assertEqual(len(stop_handlers), 1)
        handler = stop_handlers[0]
        self.assertEqual(handler["type"], "command")
        self.assertEqual(handler["command"], "python scripts/ralph_stop_hook.py")
        self.assertEqual(handler["timeout"], 60)


class TestRalphCtlAndStopHook(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name) / "ws"
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.transcript = Path(self.tmp.name) / "transcript.jsonl"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_start_status_cancel_with_utf8(self) -> None:
        start_proc = run_ctl(
            [
                "start",
                "--prompt",
                "Починить парсер и добавить тесты 🚀",
                "--max-iterations",
                "7",
                "--promise",
                "ГОТОВО",
                "--verify",
                f"{sys.executable} -c \"print('ok')\"",
                "--workspace",
                str(self.workspace),
                "--json",
            ]
        )
        self.assertEqual(start_proc.returncode, 0, start_proc.stderr)
        started = json.loads(start_proc.stdout)
        self.assertTrue(started["ok"])
        self.assertTrue(started["state"]["active"])
        self.assertEqual(started["state"]["iteration"], 1)
        self.assertEqual(started["state"]["max_iterations"], 7)
        self.assertEqual(started["state"]["promise"], "ГОТОВО")

        status_proc = run_ctl(["status", "--workspace", str(self.workspace), "--json"])
        self.assertEqual(status_proc.returncode, 0, status_proc.stderr)
        status = json.loads(status_proc.stdout)
        self.assertTrue(status["exists"])
        self.assertTrue(status["active"])
        self.assertEqual(status["state"]["prompt"], "Починить парсер и добавить тесты 🚀")

        cancel_proc = run_ctl(["cancel", "--workspace", str(self.workspace), "--json"])
        self.assertEqual(cancel_proc.returncode, 0, cancel_proc.stderr)
        cancelled = json.loads(cancel_proc.stdout)
        self.assertTrue(cancelled["cancelled"])
        self.assertEqual(cancelled["iteration"], 1)

        status_after = run_ctl(["status", "--workspace", str(self.workspace), "--json"])
        self.assertEqual(status_after.returncode, 0)
        self.assertFalse(json.loads(status_after.stdout)["exists"])

    def test_stop_hook_continues_on_unmet_promise_and_ignores_thinking(self) -> None:
        self.assertEqual(
            run_ctl(
                [
                    "start",
                    "--prompt",
                    "Implement parser",
                    "--max-iterations",
                    "5",
                    "--promise",
                    "ALL DONE",
                    "--workspace",
                    str(self.workspace),
                ]
            ).returncode,
            0,
        )
        # Put <promise>ALL DONE</promise> ONLY in `thinking`, not in visible `content`.
        write_jsonl(
            self.transcript,
            [
                {
                    "step_index": 1,
                    "source": "MODEL",
                    "type": "PLANNER_RESPONSE",
                    "thinking": "Do not emit <promise>ALL DONE</promise> yet.",
                    "content": "Still implementing the parser.",
                }
            ],
        )

        proc, out = run_stop_hook(
            {
                "conversationId": "conv-1",
                "cwd": str(self.workspace),
                "transcriptPath": str(self.transcript),
                "terminationReason": "NO_TOOL_CALL",
                "executionNum": 0,
                "continuationActive": False,
                "fullyIdle": True,
            }
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(out["decision"], "continue")
        self.assertIn("Implement parser", out["reason"])
        self.assertIn("Iteration 2/5", out["reason"])

        status = json.loads(
            run_ctl(["status", "--workspace", str(self.workspace), "--json"]).stdout
        )
        self.assertTrue(status["active"])
        self.assertEqual(status["state"]["iteration"], 2)

    def test_stop_hook_stops_on_met_promise_antigravity_and_full_transcript(self) -> None:
        self.assertEqual(
            run_ctl(
                [
                    "start",
                    "--prompt",
                    "Implement parser",
                    "--max-iterations",
                    "5",
                    "--promise",
                    "ALL DONE",
                    "--workspace",
                    str(self.workspace),
                ]
            ).returncode,
            0,
        )
        # Simulate Antigravity compact transcript truncating content, with full text in transcript_full.jsonl.
        write_jsonl(
            self.transcript,
            [
                {
                    "step_index": 3,
                    "source": "MODEL",
                    "type": "PLANNER_RESPONSE",
                    "content": "Long output truncated...",
                    "truncated_fields": ["content"],
                }
            ],
        )
        write_jsonl(
            self.transcript.with_name("transcript_full.jsonl"),
            [
                {
                    "step_index": 3,
                    "source": "MODEL",
                    "type": "PLANNER_RESPONSE",
                    "content": "Everything finished cleanly.\n<promise>ALL   DONE</promise>",
                }
            ],
        )

        proc, out = run_stop_hook(
            {
                "conversationId": "conv-1",
                "cwd": str(self.workspace),
                "transcriptPath": str(self.transcript),
                "terminationReason": "NO_TOOL_CALL",
                "executionNum": 1,
                "continuationActive": True,
                "fullyIdle": True,
            }
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotEqual(out.get("decision"), "continue")
        self.assertEqual(out.get("decision"), "stop")

        status = json.loads(
            run_ctl(["status", "--workspace", str(self.workspace), "--json"]).stdout
        )
        self.assertFalse(status["active"])
        self.assertEqual(status["state"]["stopped_reason"], "promise_met")

    def test_stop_hook_continues_on_failing_verify_and_stops_on_passing_verify(self) -> None:
        sentinel = self.workspace / "pass.flag"
        verify_cmd = (
            f'"{sys.executable}" -c '
            '"import pathlib, sys; '
            "ok = pathlib.Path('pass.flag').exists(); "
            "print('PASS' if ok else 'FAIL: pass.flag missing'); "
            'sys.exit(0 if ok else 1)"'
        )
        self.assertEqual(
            run_ctl(
                [
                    "start",
                    "--prompt",
                    "Create pass.flag so verification succeeds",
                    "--max-iterations",
                    "5",
                    "--verify",
                    verify_cmd,
                    "--workspace",
                    str(self.workspace),
                ]
            ).returncode,
            0,
        )

        # Iteration 1: pass.flag does not exist -> verify fails -> MUST continue.
        proc1, out1 = run_stop_hook(
            {
                "conversationId": "conv-verify",
                "cwd": str(self.workspace),
                "terminationReason": "NO_TOOL_CALL",
                "executionNum": 0,
                "continuationActive": False,
                "fullyIdle": True,
            }
        )
        self.assertEqual(proc1.returncode, 0, proc1.stderr)
        self.assertEqual(out1["decision"], "continue")
        self.assertIn("FAIL: pass.flag missing", out1["reason"])
        self.assertIn("Create pass.flag", out1["reason"])

        # Now agent creates pass.flag -> verify passes -> MUST stop.
        sentinel.write_text("ok", encoding="utf-8")
        proc2, out2 = run_stop_hook(
            {
                "conversationId": "conv-verify",
                "cwd": str(self.workspace),
                "terminationReason": "NO_TOOL_CALL",
                "executionNum": 1,
                "continuationActive": True,
                "fullyIdle": True,
            }
        )
        self.assertEqual(proc2.returncode, 0, proc2.stderr)
        self.assertEqual(out2["decision"], "stop")

        status = json.loads(
            run_ctl(["status", "--workspace", str(self.workspace), "--json"]).stdout
        )
        self.assertFalse(status["active"])
        self.assertEqual(status["state"]["stopped_reason"], "verify_passed")
        self.assertEqual(status["state"]["last_verify_exit_code"], 0)

    def test_false_positive_promise_rejected_when_verify_fails(self) -> None:
        failing_cmd = f'"{sys.executable}" -c "import sys; print(\'2 tests failed\'); sys.exit(1)"'
        self.assertEqual(
            run_ctl(
                [
                    "start",
                    "--prompt",
                    "Fix tests",
                    "--max-iterations",
                    "4",
                    "--promise",
                    "DONE",
                    "--verify",
                    failing_cmd,
                    "--workspace",
                    str(self.workspace),
                ]
            ).returncode,
            0,
        )
        write_jsonl(
            self.transcript,
            [
                {
                    "role": "assistant",
                    "content": "All set! <promise>DONE</promise>",
                }
            ],
        )

        proc, out = run_stop_hook(
            {
                "conversationId": "conv-gate",
                "cwd": str(self.workspace),
                "transcriptPath": str(self.transcript),
                "terminationReason": "NO_TOOL_CALL",
                "executionNum": 0,
                "continuationActive": False,
            }
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(out["decision"], "continue")
        self.assertIn("2 tests failed", out["reason"])
        self.assertIn("FAILED", out["reason"])

    def test_stops_at_max_iterations(self) -> None:
        self.assertEqual(
            run_ctl(
                [
                    "start",
                    "--prompt",
                    "Iterate up to cap",
                    "--max-iterations",
                    "2",
                    "--promise",
                    "NEVER",
                    "--workspace",
                    str(self.workspace),
                ]
            ).returncode,
            0,
        )
        write_jsonl(
            self.transcript,
            [{"source": "MODEL", "type": "PLANNER_RESPONSE", "content": "working..."}],
        )

        # Iteration 1 finishes -> continue into iteration 2.
        _, out1 = run_stop_hook(
            {
                "conversationId": "conv-cap",
                "cwd": str(self.workspace),
                "transcriptPath": str(self.transcript),
                "terminationReason": "NO_TOOL_CALL",
                "executionNum": 0,
                "continuationActive": False,
            }
        )
        self.assertEqual(out1["decision"], "continue")

        # Iteration 2 finishes -> hits max_iterations (2/2) -> MUST stop.
        _, out2 = run_stop_hook(
            {
                "conversationId": "conv-cap",
                "cwd": str(self.workspace),
                "transcriptPath": str(self.transcript),
                "terminationReason": "NO_TOOL_CALL",
                "executionNum": 1,
                "continuationActive": True,
            }
        )
        self.assertEqual(out2["decision"], "stop")

        status = json.loads(
            run_ctl(["status", "--workspace", str(self.workspace), "--json"]).stdout
        )
        self.assertFalse(status["active"])
        self.assertEqual(status["state"]["stopped_reason"], "max_iterations_reached")

    def test_immediately_stops_on_terminal_reasons(self) -> None:
        for reason in (
            "USER_CANCELED",
            "ERROR",
            "MAX_INVOCATIONS",
            "MAX_FORCED_INVOCATIONS",
            "MAX_TOKEN_BUDGET_EXCEEDED",
        ):
            with self.subTest(terminationReason=reason):
                self.assertEqual(
                    run_ctl(
                        [
                            "start",
                            "--prompt",
                            "Do work",
                            "--max-iterations",
                            "10",
                            "--promise",
                            "DONE",
                            "--workspace",
                            str(self.workspace),
                        ]
                    ).returncode,
                    0,
                )
                proc, out = run_stop_hook(
                    {
                        "conversationId": f"conv-{reason}",
                        "cwd": str(self.workspace),
                        "terminationReason": reason,
                        "executionNum": 0,
                        "continuationActive": False,
                    }
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(out["decision"], "stop")
                status = json.loads(
                    run_ctl(["status", "--workspace", str(self.workspace), "--json"]).stdout
                )
                self.assertFalse(status["active"])
                self.assertEqual(status["state"]["stopped_reason"], f"termination:{reason}")

    def test_conversation_isolation(self) -> None:
        self.assertEqual(
            run_ctl(
                [
                    "start",
                    "--prompt",
                    "Work in conv-A",
                    "--max-iterations",
                    "5",
                    "--promise",
                    "DONE",
                    "--workspace",
                    str(self.workspace),
                    "--conversation-id",
                    "conv-A",
                ]
            ).returncode,
            0,
        )
        # Another conversation in the same workspace must NOT continue or alter conv-A's state.
        proc, out = run_stop_hook(
            {
                "conversationId": "conv-B",
                "cwd": str(self.workspace),
                "terminationReason": "NO_TOOL_CALL",
                "executionNum": 0,
            }
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(out["decision"], "stop")

        status = json.loads(
            run_ctl(["status", "--workspace", str(self.workspace), "--json"]).stdout
        )
        self.assertTrue(status["active"])
        self.assertEqual(status["state"]["iteration"], 1)

    def test_plugin_data_per_conversation_storage(self) -> None:
        plugin_data_dir = Path(self.tmp.name) / "plugin_data"
        env = {
            "PLUGIN_DATA": str(plugin_data_dir),
            "ANTIGRAVITY_CONVERSATION_ID": "conv-pdata-1",
        }
        start_proc = run_ctl(
            [
                "start",
                "--prompt",
                "Work in PLUGIN_DATA isolated state",
                "--max-iterations",
                "3",
                "--promise",
                "DONE",
                "--workspace",
                str(self.workspace),
                "--use-plugin-data",
                "--json",
            ],
            env=env,
        )
        self.assertEqual(start_proc.returncode, 0, start_proc.stderr)
        state_path = Path(json.loads(start_proc.stdout)["state_path"])
        self.assertTrue(str(state_path).startswith(str(plugin_data_dir)))

        # Stop hook for conv-pdata-1 finds PLUGIN_DATA state and continues on unmet promise.
        proc, out = run_stop_hook(
            {
                "conversationId": "conv-pdata-1",
                "cwd": str(self.workspace),
                "terminationReason": "NO_TOOL_CALL",
                "executionNum": 0,
            },
            env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(out["decision"], "continue")


if __name__ == "__main__":
    unittest.main()
