---
name: kmc-gain
description: >-
  Show the kmc-rules impact scoreboard: counts of rule signals in the repository's production
  code, such as copied code, fallback reads, asserts and assert-like guards, broad excepts,
  library side effects, and gaps in public docstrings and types, for the current tree and a
  base commit. One-shot and read-only. Use for /kmc-gain, or "what did kmc-refactor change".
argument-hint: "[base-ref]"
license: MIT
---

# kmc-gain

Show how far the repository's production code has moved toward kmc-rules. This is a one-shot display: edit nothing and leave the level as it is.

## 1. Measure

Run the kmc-rules scanner from the repository root, with this skill's directory in place of `<skill-dir>`:

```sh
python3 <skill-dir>/../kmc-rules/scripts/kmc_scan.py --base REF
```

- Base: the ref the user names. Nothing named: `HEAD` when the worktree has uncommitted changes; otherwise omit `--base` to show current counts only.
- If the test suite runs in a few minutes, run it on the current tree and add one line under the board: `Tests: N passed, M failed.` Don't run it on the base.

## 2. Show

Print the scanner's board unchanged in a code block. After it, add at most three lines: the largest change, the largest count left, and the command that addresses it (`kmc-review` for a diff, `kmc-refactor` for the rest).

## Honesty boundary

Treat counts as static signals, not confirmed violations; never extrapolate time, cost, or bugs saved, or invent numbers the scanner or test run didn't produce.
