---
name: kmc-review
description: >-
  Review a diff against kmc-rules at the session's level: only the changed lines, plus
  callers and references left stale. Lists numbered findings with the rule broken and the
  fix; changes no code. Use for /kmc-review, or when asked for a kmc-rules review of a
  change, commit, branch, or pull request.
argument-hint: "[uncommitted|staged|<commit-range>|<branch>|<PR>]"
license: MIT
---

# kmc-review

Check a change against [`../kmc-rules/SKILL.md`](../kmc-rules/SKILL.md) at the session's level (default **lite**). Review only what the change adds or alters. This is a report: change no code.

## 1. Pick the diff

Review what the user names (`uncommitted`, `staged`, commit/range, branch against base, or PR); default uncommitted changes, or the last commit if clean.

## 2. Check

- Run the scanner from the repository root on changed lines (replacing `<skill-dir>` with this skill's directory; `<base>` is `HEAD` for uncommitted, `HEAD~1` for the last commit, or merge base for a branch): `python3 <skill-dir>/../kmc-rules/scripts/kmc_scan.py --changed <base>`. For staged changes, skip signals on unstaged lines. When the diff touches `docs/` or `outputs/`, also run `--records`.
- Check beyond the diff for callers, messages, docstrings, tests, docs, `.env.example`, `examples/`, or leftover hardcoded literals left stale by changed contracts or newly configured values.
- Report bugs in changed lines even when no rule names them.
- Run the repository's linter on changed files and fast tests covering them.

## 3. Output

Start with `What this change does:` in one or two sentences. Number findings across three groups (skip empty ones), naming the rule, file/line, problem, and smallest compliant fix:

- **Must fix:** bugs, and rule breaks causing failures or silent wrong results (stale caller, fallback on required value, swallowed error).
- **Should fix:** other rule breaks.
- **Nice to have:** style and layout.

```markdown
2. **Required field read with a fallback** (`src/train.py:42`, *Read required values directly*)
   - Problem: `cfg.get("lr", 1e-4)` repeats the YAML default, so a missing key trains silently at 1e-4.
   - Fix: read `cfg.lr`.
```

A conflict with repository agent instructions (`AGENTS.md`/`CLAUDE.md`) isn't a finding; note it once at the end. End with `Verdict: Ship.` or `Verdict: fix <numbers> first.`, plus `Not checked:` if anything material couldn't be verified. With no findings, write `What this change does:`, then `Follows kmc-rules. Ship.` and one line on what was checked.
