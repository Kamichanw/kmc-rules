---
name: kmc-review
description: >-
  Review a diff against kmc-rules at the session's level: only the changed lines, plus the
  callers and references the change left stale. Lists numbered findings with the rule each one
  breaks and the fix; changes no code. Use for /kmc-review, or when the user asks for a
  kmc-rules review of a change, commit, branch, or pull request.
argument-hint: "[uncommitted|staged|<commit-range>|<branch>|<PR>]"
license: MIT
---

# kmc-review

Check a change against the kmc-rules skill ([`../kmc-rules/SKILL.md`](../kmc-rules/SKILL.md)) at the session's level, or **lite** when none is set. Review only what the change adds or alters. This is a report: change no code.

## 1. Pick the diff

- Review what the user names: uncommitted or staged changes, a commit or range, a branch against its base, or a pull request. Nothing named: the uncommitted changes, or the last commit if there are none.
- Read the whole diff, and enough of the surrounding code to understand each hunk: the function it sits in, the callers of a changed contract, and the configuration it reads.

## 2. Check

- Check each changed line against the rules for code you write, and leave reorganization the change didn't need, such as splitting modules or merging copies elsewhere, to `kmc-refactor`.
- Run the scanner from the repository root on the lines the diff changed: `python3 <skill-dir>/../kmc-rules/scripts/kmc_scan.py --changed <base>`, where `<skill-dir>` is this skill's directory and `<base>` is the commit the diff starts from (`HEAD` for uncommitted changes, `HEAD~1` for the last commit, the merge base for a branch). Check each signal it lists; one that holds is a finding. For staged changes it also sees unstaged edits, so skip signals on lines that aren't staged. A signal the change removed by reshaping code, such as an `assert` rewritten as `if not ...: raise`, still gets its rule's check.
- A changed contract is part of the change: search for the callers, including those that load a module by path or look a name up with `getattr`, and the messages, docstrings, tests, and docs it left stale, and report them even outside the diff.
- A value the change moves into configuration is part of it too: search the package for the literal it replaces.
- When the change adds to a weekly work-memory file, check every entry in that file against the kmc-rules records rules.
- Report a bug in the changed lines even when no rule names it.
- Run the repository's linter on the changed files, and the tests that cover them when they are fast.

## 3. Confirm each finding

- Every finding names the rule, the line, and what goes wrong because of it. Re-read the line to confirm it.
- A conflict with the repository's own agent instructions isn't a finding; name it once at the end.
- Propose the smallest fix that satisfies the rule.

## 4. Output

Start with `What this change does:` in one or two sentences. Then number the findings across three groups, skipping empty ones:

- **Must fix:** bugs, and rule breaks that make a run fail or silently give wrong results, such as a stale caller, a fallback on a required value, or a swallowed error.
- **Should fix:** other breaks of a rule.
- **Nice to have:** style and layout.

```markdown
2. **Required field read with a fallback** (`src/train.py:42`, *Read required values directly*)
   - Problem: `cfg.get("lr", 1e-4)` repeats the YAML default, so a missing key trains silently at 1e-4.
   - Fix: read `cfg.lr`.
```

End with `Verdict: Ship.` or `Verdict: fix 1 and 3 first.`, and a `Not checked:` line when something mattered that you couldn't check. With nothing found, write `What this change does:`, then `Follows kmc-rules. Ship.` and one line on what you checked.
