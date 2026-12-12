"""Tests for hooks/kmc_hook.py session lifecycle, command parsing, and SKILL.md integration."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_HOOK_PATH = _REPO_ROOT / "hooks" / "kmc_hook.py"


def _load_hook_module():
    spec = importlib.util.spec_from_file_location("kmc_hook", _HOOK_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_HOOK = _load_hook_module()


class KmcHookTest(unittest.TestCase):
    """Verify kmc_hook.py behavior across session-start, user-prompt, and subagent-start."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.plugin_data = self.tmp / "plugin_data"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run_hook(self, event: str, payload: dict, project: Path) -> str | None:
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(self.tmp / "home"),
            "CLAUDE_PLUGIN_DATA": str(self.plugin_data),
            "CLAUDE_PROJECT_DIR": str(project),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        proc = subprocess.run(
            [sys.executable, "-B", str(_HOOK_PATH), event],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            env=env,
            check=True,
        )
        if not proc.stdout.strip():
            return None
        data = json.loads(proc.stdout)
        return data["hookSpecificOutput"]["additionalContext"]

    def test_rules_context_parses_real_skill_for_all_levels(self) -> None:
        for level in ("off", "lite", "full"):
            context = _HOOK._rules_context(level, "unit test")
            self.assertIn(f"kmc-rules is active at level {level} for this session (unit test).", context)
            self.assertIn("Keep configuration in one place", context)
            self.assertIn("Let failures surface", context)
            for forbidden in ("Project types", "kmc-review", "kmc-gain"):
                self.assertNotIn(forbidden, context)
            self.assertNotIn("- Levels", context)

    def test_precedence_repo_setting_python_detection_and_non_python(self) -> None:
        empty_proj = self.tmp / "non_python"
        empty_proj.mkdir()
        self.assertIsNone(self._run_hook("session-start", {"session_id": "s_empty"}, empty_proj))
        self.assertIsNone(self._run_hook("subagent-start", {"session_id": "s_empty"}, empty_proj))

        py_proj = self.tmp / "python_proj"
        py_proj.mkdir()
        (py_proj / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
        py_ctx = self._run_hook("session-start", {"session_id": "s_py", "source": "startup"}, py_proj)
        self.assertIsNotNone(py_ctx)
        self.assertIn("active at level lite for this session (the default for Python projects)", py_ctx)

        agents_proj = self.tmp / "agents_proj"
        agents_proj.mkdir()
        (agents_proj / "AGENTS.md").write_text("kmc-rules level: full\n", encoding="utf-8")
        (agents_proj / "CLAUDE.md").write_text("kmc-rules level: off\n", encoding="utf-8")
        agents_ctx = self._run_hook("session-start", {"session_id": "s_agents", "source": "startup"}, agents_proj)
        self.assertIsNotNone(agents_ctx)
        self.assertIn("active at level full for this session (set by AGENTS.md)", agents_ctx)

        claude_proj = self.tmp / "claude_proj"
        claude_proj.mkdir()
        (claude_proj / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
        (claude_proj / "CLAUDE.md").write_text("kmc-rules level: off\n", encoding="utf-8")
        self.assertIsNone(self._run_hook("session-start", {"session_id": "s_claude", "source": "startup"}, claude_proj))

    def test_user_prompt_switches_status_non_matches_and_subagent(self) -> None:
        proj = self.tmp / "proj"
        proj.mkdir()
        (proj / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
        self._run_hook("session-start", {"session_id": "s1", "source": "startup"}, proj)

        sub = self._run_hook("subagent-start", {"session_id": "s1"}, proj)
        self.assertIsNotNone(sub)
        self.assertIn("kmc-rules is active at level lite in this session.", sub)
        self.assertNotIn("Project type", sub)

        # Bare slash command reports current active level.
        status = self._run_hook("user-prompt", {"session_id": "s1", "prompt": "/kmc-rules:kmc-rules"}, proj)
        self.assertEqual(status, "kmc-rules is active at level lite for this session.")

        # Slash command switches level.
        switched = self._run_hook("user-prompt", {"session_id": "s1", "prompt": "/kmc-rules:kmc-rules full"}, proj)
        self.assertEqual(switched, "kmc-rules level is now full for this session.")

        # Non-matching prompts and removed project-type phrases do not trigger switches.
        for ignored in ("Use kmc-rules to add an evaluation script.", "kmc-rules research", "kmc-rules general"):
            self.assertIsNone(self._run_hook("user-prompt", {"session_id": "s1", "prompt": ignored}, proj))

        # Turning off silences subagent briefing.
        off_msg = self._run_hook("user-prompt", {"session_id": "s1", "prompt": "kmc-rules off"}, proj)
        self.assertIn("kmc-rules is now off for this session", off_msg)
        self.assertIsNone(self._run_hook("subagent-start", {"session_id": "s1"}, proj))

        # Switching back on via plain Chinese prompt returns full rules context.
        on_msg = self._run_hook("user-prompt", {"session_id": "s1", "prompt": "切换到 kmc-rules full。"}, proj)
        self.assertIsNotNone(on_msg)
        self.assertIn("kmc-rules is active at level full for this session (switched on by the user).", on_msg)
        self.assertIn("Its rules, by section:", on_msg)

    def test_state_persists_across_compact_resume_and_legacy_files(self) -> None:
        proj = self.tmp / "proj_persist"
        proj.mkdir()
        (proj / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")

        self._run_hook("session-start", {"session_id": "s_keep", "source": "startup"}, proj)
        self._run_hook("user-prompt", {"session_id": "s_keep", "prompt": "kmc-rules full"}, proj)

        for source in ("compact", "resume"):
            restored = self._run_hook("session-start", {"session_id": "s_keep", "source": source}, proj)
            self.assertIsNotNone(restored)
            self.assertIn("active at level full for this session (kept from earlier in this session)", restored)

        # Legacy state file containing a trailing type token still restores the level cleanly.
        legacy_file = self.plugin_data / "levels" / "s_legacy"
        legacy_file.parent.mkdir(parents=True, exist_ok=True)
        legacy_file.write_text("full research", encoding="utf-8")

        sub = self._run_hook("subagent-start", {"session_id": "s_legacy"}, proj)
        self.assertIsNotNone(sub)
        self.assertIn("active at level full in this session.", sub)

        resumed = self._run_hook("session-start", {"session_id": "s_legacy", "source": "resume"}, proj)
        self.assertIsNotNone(resumed)
        self.assertIn("active at level full for this session (kept from earlier in this session)", resumed)
        self.assertEqual(legacy_file.read_text(encoding="utf-8"), "full")


if __name__ == "__main__":
    unittest.main()
