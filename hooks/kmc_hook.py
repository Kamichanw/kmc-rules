"""Keep kmc-rules active through a session: announce the level and rules at start, track switches, brief subagents.

Claude Code and Codex run it as `python3 kmc_hook.py <event>` with the hook payload as JSON on stdin, where
`<event>` is `session-start`, `user-prompt`, or `subagent-start`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

_LEVELS = ("off", "lite", "full")
_SKILL_DIR = Path(__file__).resolve().parent.parent / "skills" / "kmc-rules"
_REPO_LEVEL = re.compile(r"kmc-rules level:\s*(off|lite|full)\b", re.IGNORECASE)
_SLASH_COMMAND = re.compile(r"^\s*[/$]kmc-rules(?::kmc-rules)?(?=\s|$)\s*(\S*)", re.IGNORECASE)
_PLAIN_COMMAND = re.compile(
    r"^\s*(?:use\s+|switch\s+to\s+|用\s*|切换到?\s*)?kmc-rules\s+(off|lite|full)\s*[.!。！]?\s*$", re.IGNORECASE
)
_PYTHON_MARKERS = ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "environment.yml", "Pipfile")
_STATE_TTL_SECONDS = 30 * 24 * 3600


def main() -> None:
    """Answer one hook event with the context it should add, if any."""
    handlers = {
        "session-start": ("SessionStart", _session_start),
        "user-prompt": ("UserPromptSubmit", _user_prompt),
        "subagent-start": ("SubagentStart", _subagent_start),
    }
    event_name, handler = handlers[sys.argv[1]]
    payload = _read_payload()
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd())
    session = payload.get("session_id") or hashlib.sha256(str(project).encode()).hexdigest()
    context = handler(payload, project, _state_dir() / re.sub(r"[^A-Za-z0-9_-]", "_", session))
    if context:
        output = {"hookSpecificOutput": {"hookEventName": event_name, "additionalContext": context}}
        sys.stdout.write(json.dumps(output))


# ------------------------------------------------------------------
# Events
# ------------------------------------------------------------------


def _session_start(payload: dict, project: Path, state: Path) -> str | None:
    saved_level = _read_level(state)
    if payload.get("source") in ("compact", "resume") and saved_level is not None:
        level, origin = saved_level, "kept from earlier in this session"
    else:
        level, origin = _default_level(project)
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(level, encoding="utf-8")
    now = time.time()
    for old in state.parent.iterdir():
        if now - old.stat().st_mtime > _STATE_TTL_SECONDS:
            old.unlink(missing_ok=True)  # another session may prune it first
    return None if level == "off" else _rules_context(level, origin)


def _user_prompt(payload: dict, project: Path, state: Path) -> str | None:
    prompt = payload.get("prompt", "")
    if command := _SLASH_COMMAND.match(prompt):
        requested, loads_skill = command[1].lower(), True
    elif command := _PLAIN_COMMAND.match(prompt):
        requested, loads_skill = command[1].lower(), False
    else:
        return None
    current = _read_level(state) or "off"
    if requested not in _LEVELS:
        if current != "off":
            return f"kmc-rules is active at level {current} for this session."
        default, _ = _default_level(project)
        requested = "lite" if default == "off" else default
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(requested, encoding="utf-8")
    if requested == "off":
        return "kmc-rules is now off for this session: stop applying its rules until the user turns them back on."
    if current == "off" and not loads_skill:
        return _rules_context(requested, "switched on by the user")
    return f"kmc-rules level is now {requested} for this session."


def _subagent_start(payload: dict, project: Path, state: Path) -> str | None:
    level = _read_level(state) or "off"
    if level == "off":
        return None
    return (
        f"kmc-rules is active at level {level} in this session. Before you write or change code, read "
        f"{_SKILL_DIR / 'SKILL.md'} and follow it; relative links in it resolve against {_SKILL_DIR}."
    )


# ------------------------------------------------------------------
# Levels and context
# ------------------------------------------------------------------


def _default_level(project: Path) -> tuple[str, str]:
    """Pick the level a new session starts at: the repository's own setting, else lite for Python projects."""
    for name in ("AGENTS.md", "CLAUDE.md"):
        path = project / name
        if path.is_file() and (setting := _REPO_LEVEL.search(path.read_text(encoding="utf-8", errors="replace"))):
            return setting[1].lower(), f"set by {name}"
    patterns = ("*.py", "*/__init__.py", "src/*.py", "src/*/*.py", "scripts/*.py")
    if any((project / marker).is_file() for marker in _PYTHON_MARKERS) or any(
        next(project.glob(pattern), None) is not None for pattern in patterns
    ):
        return "lite", "the default for Python projects"
    return "off", "not a Python project"


def _rules_context(level: str, origin: str) -> str:
    """Announce the level with an index of the rule names, read from the skill.

    The whole skill is larger than the context Claude Code passes through from a hook, so the agent loads it itself.
    """
    skill = (_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    meaning = re.search(rf"^\| \*\*{level}\*\*[^|]*\| (.+?) \|$", skill, re.MULTILINE)[1]
    sections: list[tuple[str, list[str]]] = []
    for line in skill.splitlines():
        if line.startswith("## "):
            sections.append((line[3:], []))
        elif sections and (rule := re.match(r"\*\*(.+?)[.:]?\*\*", line)):
            sections[-1][1].append(rule[1])
    index = "\n".join(
        f"- {title}: {'; '.join(rules)}." if rules else f"- {title}." for title, rules in sections if title != "Levels"
    )
    return (
        f"kmc-rules is active at level {level} for this session ({origin}). At {level}: {meaning}\n\n"
        f"Before you write, change, or review code, load the kmc-rules skill and follow it: invoke the skill, or "
        f"read {_SKILL_DIR / 'SKILL.md'}, whose relative links resolve against {_SKILL_DIR}. Its rules, by section:\n"
        f"{index}\n\n"
        f'The user switches the level with `/kmc-rules:kmc-rules lite|full|off` or by saying "kmc-rules off".'
    )


def _read_level(state: Path) -> str | None:
    """Read the saved session level, tolerating legacy state files with trailing tokens."""
    if not state.is_file():
        return None
    parts = state.read_text(encoding="utf-8", errors="replace").split()
    return parts[0] if parts and parts[0] in _LEVELS else None


def _state_dir() -> Path:
    for variable in ("CLAUDE_PLUGIN_DATA", "PLUGIN_DATA"):
        if os.environ.get(variable):
            return Path(os.environ[variable]) / "levels"
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "kmc-rules" / "levels"


def _read_payload() -> dict:
    """Read the hook payload, giving up after a second so a stdin that never closes can't stall the session."""
    chunks = []
    reader = threading.Thread(target=lambda: chunks.append(sys.stdin.read()), daemon=True)
    reader.start()
    reader.join(1.0)
    try:
        return json.loads(chunks[0].lstrip("﻿")) if chunks and chunks[0].strip() else {}
    except json.JSONDecodeError:
        return {}


if __name__ == "__main__":
    main()
