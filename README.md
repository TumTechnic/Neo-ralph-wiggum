# Neo ralph-wiggum

> **What does "Neo" mean?**  
> In **Neo** plugins, **Neo** means **full native Antigravity support** — built from the ground up for Antigravity's native `plugin.json`, `hooks.json` (`Stop` lifecycle contract), `skills/`, cross-platform Python runtime, and `transcript.jsonl` format without Claude Code shims or fragile shell workarounds.

**Neo ralph-wiggum** is a rock-solid native Antigravity rebuild of the Ralph Wiggum / `ralph-loop` autonomous iterative development technique.

---

## English Documentation

### Why Neo ralph-wiggum Is Better Than the Upstream Version

| Capability | Upstream `ralph-loop` (Claude Code) | **Neo ralph-wiggum** (Antigravity) |
| :--- | :--- | :--- |
| Runtime & OS support | Bash + `jq` + `perl` (breaks on Windows / WSL) | **Pure Python 3 stdlib** — identical on Windows, macOS, and Linux with clean UTF-8 handling |
| Completion verification | Text-only `<promise>` tag matching | **Both `<promise>` detection AND real `--verify` command gating** (e.g. `--verify "pytest"`, `--verify "npm test"`), preventing false-positive "I'm done!" exits |
| Antigravity `Stop` hook contract | Claude Code `decision: "block"` schema | **Native Antigravity `Stop` contract** (`decision: "continue"` / `"stop"`, `reason`, `terminationReason`, `continuationActive`, `executionNum`, `transcriptPath`) |
| Transcript parsing | Claude-only `role: "assistant"` + `jq` | **Native Antigravity `transcript.jsonl` (`PLANNER_RESPONSE`) + `transcript_full.jsonl` fallback** (and standard chat JSONL), ignoring `thinking` blocks |
| Safety guardrails | Unlimited iterations by default | **Always-enforced `max_iterations` cap** plus immediate stop on `USER_CANCELED`, `ERROR`, `MAX_INVOCATIONS`, `MAX_FORCED_INVOCATIONS`, and `MAX_TOKEN_BUDGET_EXCEEDED` |
| State isolation | Single `.claude/ralph-loop.local.md` | **Per-conversation isolation** (`conversationId` binding) in `<workspace>/.agents/.ralph-state.json` or `PLUGIN_DATA` |

### Repository Layout

```text
Neo-ralph-wiggum/
├── plugin.json                  # Native Antigravity plugin manifest (ships disabled: true)
├── hooks.json                   # Native Stop hook calling python scripts/ralph_stop_hook.py (60s timeout)
├── scripts/
│   ├── ralph_state.py           # Atomic UTF-8 state storage & path/isolation helpers
│   ├── ralph_ctl.py             # CLI controller: start | status | cancel
│   └── ralph_stop_hook.py       # Antigravity Stop hook with promise + --verify gates
├── skills/
│   ├── ralph-loop/SKILL.md      # Skill to start and manage iterative Ralph loops
│   └── cancel-ralph/SKILL.md    # Skill to cancel an active Ralph loop
├── tests/
│   └── test_ralph.py            # End-to-end Python unittest suite
├── LICENSE                      # Apache License 2.0
└── README.md
```

### Installation & Enabling

1. Copy or clone `Neo-ralph-wiggum` into your Antigravity plugins directory:
   - Global: `~/.gemini/config/plugins/neo-ralph-wiggum`
   - Workspace: `<workspace>/.agents/plugins/neo-ralph-wiggum`
2. This plugin ships with `"disabled": true` in `plugin.json` by default so its `Stop` hook only activates when you opt in. Enable **Neo ralph-wiggum** in Antigravity Customizations (or via `agy plugin enable neo-ralph-wiggum`).

### Quick Start

#### Via Skills in Antigravity
- Ask Antigravity: *"Start a Ralph loop to fix all failing tests with `--verify "pytest"` and max 10 iterations."*
- Ask Antigravity: *"Cancel the active Ralph loop."*

#### Via CLI (`scripts/ralph_ctl.py`)

```bash
# Start a loop gated by BOTH a real test command and a completion promise
python scripts/ralph_ctl.py start \
  --prompt "Fix the failing parser tests and keep the diff minimal." \
  --max-iterations 10 \
  --promise "TESTS GREEN" \
  --verify "pytest" \
  --workspace "/path/to/project"

# Check loop status
python scripts/ralph_ctl.py status --workspace "/path/to/project"

# Cancel an active loop
python scripts/ralph_ctl.py cancel --workspace "/path/to/project"
```

### Running the Test Suite

```bash
python -m unittest discover -s tests -v
```

### Upstream Attribution & License

- Original Ralph Wiggum technique: **Geoffrey Huntley** (<https://ghuntley.com/ralph/>)
- Upstream Claude Code plugin reference: **Anthropic** (`ralph-loop` in `claude-plugins-official`, Apache License 2.0)
- License: **Apache License 2.0** — see [LICENSE](./LICENSE).

---

## Документация на русском языке

> **Что означает «Neo»?**  
> В плагинах серии **Neo** префикс **`Neo` означает полную поддержку Antigravity** (полную нативную поддержку Antigravity) — плагин изначально спроектирован под нативные `plugin.json`, `hooks.json` (контракт хука `Stop`), `skills/`, кроссплатформенный Python 3 и формат `transcript.jsonl`, без костылей под Claude Code и хрупких bash-скриптов.

**Neo ralph-wiggum** — нативная пересборка техники автономных итеративных циклов разработки Ralph Wiggum / `ralph-loop` специально для Antigravity.

### Чем Neo ralph-wiggum лучше оригинальной версии для Claude Code

- **Кроссплатформенный Python 3 (Windows / macOS / Linux)** — никаких проблем с `bash`, `jq`, `perl`, Git Bash или WSL, корректная работа с UTF-8 (включая кириллицу) на всех платформах.
- **Двойной контроль завершения: `<promise>` + реальная проверка `--verify`** — можно указать не только тег `<promise>DONE</promise>`, но и реальную команду проверки (например, `--verify "pytest"` или `--verify "npm test"`). `Stop`-хук сам запускает команду перед завершением и не позволяет агенту остановиться по ложному «Готово!», если тесты падают.
- **Нативный контракт Antigravity `Stop` hook** — корректная обработка `terminationReason`, `continuationActive`, `executionNum`, `transcriptPath` (с поддержкой нативного `PLANNER_RESPONSE` и `transcript_full.jsonl`, без ложных срабатываний на блоке `thinking`) и возврат `{"decision": "continue", "reason": "..."}` / `{"decision": "stop"}`.
- **Жёсткие предохранители безопасности** — лимит `--max-iterations` соблюдается всегда; цикл немедленно останавливается при `USER_CANCELED`, `ERROR`, `MAX_INVOCATIONS`, `MAX_FORCED_INVOCATIONS` и `MAX_TOKEN_BUDGET_EXCEEDED`.
- **Изоляция состояния по диалогу и воркспейсу** — состояние хранится атомарно в `<workspace>/.agents/.ralph-state.json` (или в `PLUGIN_DATA`) с привязкой к `conversationId`.

### Установка и включение

1. Скопируйте папку `Neo-ralph-wiggum` в каталог плагинов Antigravity:
   - Глобально: `~/.gemini/config/plugins/neo-ralph-wiggum`
   - Для проекта: `<workspace>/.agents/plugins/neo-ralph-wiggum`
2. По умолчанию плагин поставляется с `"disabled": true` в `plugin.json`, чтобы `Stop`-хук не активировался без вашего согласия. Включите **Neo ralph-wiggum** в разделе Customizations Antigravity (или командой `agy plugin enable neo-ralph-wiggum`).

### Быстрый старт

```bash
# Запуск цикла с проверкой реальной командой и promise-тегом
python scripts/ralph_ctl.py start \
  --prompt "Почини все падающие тесты и приведи код в порядок." \
  --max-iterations 10 \
  --promise "ГОТОВО" \
  --verify "pytest" \
  --workspace "/path/to/project"

# Проверка статуса цикла
python scripts/ralph_ctl.py status --workspace "/path/to/project"

# Отмена активного цикла
python scripts/ralph_ctl.py cancel --workspace "/path/to/project"
```

### Запуск тестов

```bash
python -m unittest discover -s tests -v
```

### Благодарности и лицензия

- Оригинальная техника Ralph Wiggum: **Geoffrey Huntley** (<https://ghuntley.com/ralph/>)
- Оригинальный плагин для Claude Code: **Anthropic** (`ralph-loop` из `claude-plugins-official`, Apache-2.0)
- Лицензия: **Apache License 2.0** — см. [LICENSE](./LICENSE).
