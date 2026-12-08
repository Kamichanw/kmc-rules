"""Tests for skills/kmc-rules/scripts/kmc_scan.py contracts, signals, and --records checks."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SCAN_PATH = _REPO_ROOT / "skills" / "kmc-rules" / "scripts" / "kmc_scan.py"
_SKILL_MD = _REPO_ROOT / "skills" / "kmc-rules" / "SKILL.md"
_RECORDS_MD = _REPO_ROOT / "skills" / "kmc-rules" / "records.md"


def _load_scan_module():
    spec = importlib.util.spec_from_file_location("kmc_scan", _SCAN_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["kmc_scan"] = module
    spec.loader.exec_module(module)
    return module


_SCAN = _load_scan_module()


class KmcScanContractTest(unittest.TestCase):
    """Verify scanner rule titles match SKILL.md / records.md and self-scan stays clean."""

    def test_signal_and_record_titles_match_markdown_verbatim(self) -> None:
        skill_text = _SKILL_MD.read_text(encoding="utf-8").replace("`", "")
        records_text = _RECORDS_MD.read_text(encoding="utf-8").replace("`", "")

        self.assertEqual(_SCAN._SIGNALS["repeated_settings"][1], "Keep configuration in one place")
        self.assertEqual(_SCAN._SIGNALS["config_defaults"][1], "Keep configuration in one place")
        for key, (_, rule) in _SCAN._SIGNALS.items():
            with self.subTest(signal=key, rule=rule):
                self.assertTrue(
                    f"**{rule}" in skill_text or f"## {rule}" in skill_text,
                    f"Missing SKILL.md title for {key}: {rule}",
                )

        self.assertIn("Keep docs/status.md current", _SCAN._RECORD_RULES)
        for rule in _SCAN._RECORD_RULES:
            with self.subTest(record_rule=rule):
                self.assertIn(f"**{rule}", records_text)

    def test_self_scan_reports_zero_signals_and_no_raises_row(self) -> None:
        board = subprocess.run(
            [sys.executable, "-B", str(_SCAN_PATH)],
            cwd=_REPO_ROOT,
            text=True,
            capture_output=True,
            check=True,
        ).stdout
        self.assertIn("kmc scan", board)
        self.assertNotIn("raise statements", board)
        self.assertNotIn("kmc gain", board)

        locations = subprocess.run(
            [sys.executable, "-B", str(_SCAN_PATH), "--locations"],
            cwd=_REPO_ROOT,
            text=True,
            capture_output=True,
            check=True,
        ).stdout
        self.assertIn("0 signals", locations)

        records = subprocess.run(
            [sys.executable, "-B", str(_SCAN_PATH), "--records"],
            cwd=_REPO_ROOT,
            text=True,
            capture_output=True,
            check=True,
        ).stdout
        self.assertIn("0 signals", records)


class KmcScanSignalsTest(unittest.TestCase):
    """Verify AST and static signal checks in kmc_scan._scan."""

    def test_broad_excepts_exempts_unconditional_reraise_and_flags_swallows(self) -> None:
        cases = [
            ("try:\n    f()\nexcept Exception:\n    cleanup()\n    raise\n", 0),
            ("try:\n    f()\nexcept BaseException:\n    cleanup()\n    raise\n", 0),
            ("try:\n    f()\nexcept:\n    cleanup()\n    raise\n", 0),
            ("try:\n    f()\nexcept Exception as err:\n    cleanup()\n    raise err\n", 0),
            (
                "try:\n    f()\nexcept Exception:\n    for r in rs:\n        if not r:\n"
                "            continue\n        r.close()\n    raise\n",
                0,
            ),
            ("try:\n    f()\nexcept Exception:\n    if a:\n        raise\n    else:\n        raise\n", 0),
            ("try:\n    f()\nexcept Exception:\n    try:\n        cleanup()\n    finally:\n        raise\n", 0),
            ("try:\n    f()\nexcept Exception:\n    cleanup()\n", 1),
            ("try:\n    f()\nexcept Exception as err:\n    raise RuntimeError('wrap') from err\n", 1),
            ("try:\n    f()\nexcept Exception:\n    if ok:\n        return None\n    raise\n", 1),
            (
                "for x in xs:\n    try:\n        f(x)\n    except Exception:\n"
                "        if stop:\n            break\n        raise\n",
                1,
            ),
            ("try:\n    f()\nexcept Exception:\n    if cond:\n        raise\n", 1),
        ]
        for code, expected in cases:
            with self.subTest(code=code.strip()):
                _, hits = _SCAN._scan({"pkg/mod.py": code}, 120)
                broad = [hit for hit in hits if hit.signal == "broad_excepts"]
                self.assertEqual(len(broad), expected)

    def test_side_effects_flags_load_dotenv_only_in_libraries(self) -> None:
        sources = {
            "pkg/lib_from.py": "from dotenv import load_dotenv\ndef init() -> None:\n    load_dotenv()\n",
            "pkg/lib_attr.py": "import dotenv\ndef init() -> None:\n    dotenv.load_dotenv()\n",
            "scripts/run.py": (
                '"""Run.\n\nUsage:\n    python scripts/run.py\n"""\n'
                "from dotenv import load_dotenv\nload_dotenv()\n"
            ),
            "pkg/cli.py": (
                '"""CLI.\n\nUsage:\n    mycli\n"""\n'
                "from dotenv import load_dotenv\ndef main() -> None:\n    load_dotenv()\n"
            ),
            "pkg/standalone.py": 'from dotenv import load_dotenv\nif __name__ == "__main__":\n    load_dotenv()\n',
        }
        _, hits = _SCAN._scan(sources, 120, script_modules={"pkg.cli"})
        flagged = sorted(hit.path for hit in hits if hit.signal == "side_effects")
        self.assertEqual(flagged, ["pkg/lib_attr.py", "pkg/lib_from.py"])

    def test_fallbacks_allows_env_defaults_and_flags_config_and_getattr_fallbacks(self) -> None:
        ok_sources = {
            "pkg/app.py": (
                'import os\nPORT = os.getenv("PORT", "8000")\n'
                'LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")\n'
            ),
            ".env.example": "PORT=8000\nLOG_LEVEL=INFO\n",
        }
        _, ok_hits = _SCAN._scan(ok_sources, 120)
        self.assertEqual([hit for hit in ok_hits if hit.signal == "fallbacks"], [])

        bad_py = (
            "def f(cfg, obj, row, x):\n"
            '    a = cfg.get("lr")\n'
            '    b = getattr(obj, "lr", 1e-4)\n'
            "    c = cfg.lr or 1e-4\n"
            "    d = cfg.lr if x is None else x\n"
            '    e = row.get("split", "test") == "test"\n'
            "    return a, b, c, d, e\n"
        )
        bad_sources = {
            "pkg/bad.py": bad_py,
            "configs/base.yaml": "api_key: ${oc.env:API_KEY,fallback}\n",
            ".env.example": "API_KEY=\n",
        }
        _, bad_hits = _SCAN._scan(bad_sources, 120)
        fallbacks = [hit for hit in bad_hits if hit.signal == "fallbacks"]
        self.assertEqual(len(fallbacks), 6)

    def test_env_drift_allows_sdk_vars_and_flags_missing_or_tracked_env(self) -> None:
        _, sdk_hits = _SCAN._scan(
            {"pkg/app.py": "x = 1\n", ".env.example": "OPENAI_API_KEY=\nHF_TOKEN=\n"},
            120,
        )
        self.assertEqual([hit for hit in sdk_hits if hit.signal == "env_drift"], [])

        _, tracked_hits = _SCAN._scan(
            {"pkg/app.py": "x = 1\n", ".env": "SECRET=1\n", ".env.example": "SECRET=\n"},
            120,
        )
        tracked = [hit for hit in tracked_hits if hit.signal == "env_drift"]
        self.assertEqual(len(tracked), 1)
        self.assertIn("tracked or not git-ignored", tracked[0].text)

        _, missing_example_hits = _SCAN._scan({"pkg/app.py": "x = 1\n"}, 120, has_env_file=True)
        missing_ex = [hit for hit in missing_example_hits if hit.signal == "env_drift"]
        self.assertEqual(len(missing_ex), 1)
        self.assertIn(".env.example is missing", missing_ex[0].text)

        _, undeclared_hits = _SCAN._scan(
            {"pkg/app.py": 'import os\nKEY = os.getenv("CUSTOM_API_KEY", "x")\n', ".env.example": "OTHER=\n"},
            120,
        )
        undeclared = [hit for hit in undeclared_hits if hit.signal == "env_drift"]
        self.assertEqual(len(undeclared), 1)
        self.assertIn("CUSTOM_API_KEY missing from .env.example", undeclared[0].text)

        # CLI end-to-end: git-ignored .env on disk without .env.example still triggers env_drift.
        with tempfile.TemporaryDirectory() as tmp:
            env_repo = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=env_repo, check=True)
            (env_repo / ".gitignore").write_text(".env\n", encoding="utf-8")
            (env_repo / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
            (env_repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            out = subprocess.run(
                [sys.executable, "-B", str(_SCAN_PATH), "--locations"],
                cwd=env_repo,
                text=True,
                capture_output=True,
                check=True,
            ).stdout
            self.assertIn(".env.example is missing", out)


class KmcScanRecordsTest(unittest.TestCase):
    """Verify --records checks for outputs/, docs/work-memory/, and docs/status.md."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_timestamp_dir_flags_bare_timestamps_and_allows_descriptive_names(self) -> None:
        for bare in ("2026-04-01", "20260401_153000", "2026-04-01T15:30:00Z", "15-30-00"):
            with self.subTest(bare=bare):
                self.assertIsNotNone(_SCAN._TIMESTAMP_DIR.match(bare))
        for descriptive in ("baseline-20260401", "exp_2026-04-01", "100000", "lr-1e-4"):
            with self.subTest(descriptive=descriptive):
                self.assertIsNone(_SCAN._TIMESTAMP_DIR.match(descriptive))

        dirs = (
            "outputs/2026-04-01",
            "outputs/train/15-30-00",
            "outputs/baseline-20260401",
            "outputs/exp_2026-04-01",
        )
        for rel in dirs:
            (self.repo / rel).mkdir(parents=True)
        hits = _SCAN._scan_records(self.repo)
        self.assertEqual({hit.path for hit in hits}, {"outputs/2026-04-01", "outputs/train/15-30-00"})

    def test_work_memory_relaxed_fields_and_required_status_checks(self) -> None:
        wm = self.repo / "docs" / "work-memory"
        wm.mkdir(parents=True)
        (wm / "2026-04-06.md").write_text(
            "### 2026-04-06 — Concise EN\n\n**Status:** settled. Confirmed.\n\n"
            "### 2026-04-07 — Concise ZH\n\n**状态：** provisional. 初步验证。\n",
            encoding="utf-8",
        )
        self.assertEqual(_SCAN._scan_records(self.repo), [])

        (wm / "README.md").write_text("# Index\n", encoding="utf-8")
        (wm / "2026-04-07.md").write_text(
            "### 2026-04-07 — Missing status\n\nJust notes.\n\n"
            "### 2026-04-08 — Bad status\n\n**Status:** done. Invalid.\n",
            encoding="utf-8",
        )
        hits = _SCAN._scan_records(self.repo)
        self.assertTrue(all(hit.signal == "Keep one work-memory file per week" for hit in hits))
        texts = [hit.text for hit in hits]
        self.assertTrue(any("Work-memory README is not allowed" in text for text in texts))
        self.assertTrue(any("Tuesday, not Monday" in text for text in texts))
        self.assertTrue(any("Missing Status field" in text for text in texts))
        self.assertTrue(any("Invalid or missing Status label" in text for text in texts))

    def test_status_md_allows_partial_reverse_links_and_flags_broken_or_duplicate(self) -> None:
        wm = self.repo / "docs" / "work-memory"
        wm.mkdir(parents=True)
        (wm / "2026-04-06.md").write_text(
            "### 2026-04-06 — Week 1\n\n**Status:** settled. Done.\n", encoding="utf-8"
        )
        (wm / "2026-04-13.md").write_text(
            "### 2026-04-13 — Week 2\n\n**Status:** provisional. Active.\n", encoding="utf-8"
        )
        status_md = self.repo / "docs" / "status.md"

        # Partial and reverse-order links pass cleanly.
        status_md.write_text(
            "# Status\n\n## Ongoing\n\n- Active work\n\n## Weekly memory\n\n"
            "- [2026-04-13](work-memory/2026-04-13.md)\n"
            "- [2026-04-06](work-memory/2026-04-06.md)\n",
            encoding="utf-8",
        )
        self.assertEqual(_SCAN._scan_records(self.repo), [])

        status_md.write_text(
            "# Status\n\n## Ongoing\n\n- Active work\n\n## Weekly memory\n\n"
            "- [2026-04-13](work-memory/2026-04-13.md)\n",
            encoding="utf-8",
        )
        self.assertEqual(_SCAN._scan_records(self.repo), [])

        # Broken and duplicate links are still flagged.
        status_md.write_text(
            "# Status\n\n## Ongoing\n\n- [Missing](missing.md)\n\n## Weekly memory\n\n"
            "- [2026-04-13](work-memory/2026-04-13.md)\n"
            "- [2026-04-13](work-memory/2026-04-13.md)\n",
            encoding="utf-8",
        )
        hits = _SCAN._scan_records(self.repo)
        self.assertEqual(len(hits), 2)
        self.assertTrue(all(hit.signal == "Keep docs/status.md current" for hit in hits))
        texts = [hit.text for hit in hits]
        self.assertTrue(any("Broken link: missing.md" in text for text in texts))
        self.assertTrue(any("listed more than once: 2026-04-13.md" in text for text in texts))


if __name__ == "__main__":
    unittest.main()
