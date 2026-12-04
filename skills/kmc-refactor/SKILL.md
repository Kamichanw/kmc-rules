---
name: kmc-refactor
description: >-
  Refactor existing research code to kmc-rules at the session's level: record a baseline run,
  apply the coding rules across the scope, remove redundancy, merge copied logic, group each
  directory by role, and at full move the code onto the standard stack and layout, checking
  that baseline outputs don't change. Use for /kmc-refactor, or when asked to align a
  repository or package with kmc-rules.
argument-hint: "[lite|full] [path]"
license: MIT
---

# kmc-refactor

Bring existing code in line with kmc-rules without changing what it computes. Follow every rule in [`../kmc-rules/SKILL.md`](../kmc-rules/SKILL.md), treating all code in scope as touched.

## 1. Scope and level

- Scope: the user-named path or package; default the whole repository. Level follows `kmc-rules` precedence (argument > session level > **lite**).
- Leave lint-excluded, third-party, and repo-frozen code untouched (at `full`, move third-party code into `third_party/` unchanged). Package modules that runs hash into their records are live code: refactor them.
- If the worktree has uncommitted changes, ask before starting so the refactor has a clean base to review and measure against.

## 2. Map the run

Trace each entry point end to end (config, setup, stages, evaluation, outputs, cleanup) to map module roles, cross-module contracts, and duplicated logic. Run the scanner from the repository root (replacing `<skill-dir>` with this skill's directory) and add confirmed signals to the plan:

```sh
python3 <skill-dir>/../kmc-rules/scripts/kmc_scan.py --locations
```

## 3. Record the baseline

Before changing code, run each entry point in scope twice on a tiny deterministic input (fixed seed, few samples, CPU where supported) and save outputs (metrics, output files or hashes, printed results) under `outputs/refactor/baseline-<commit>/`. Exclude outputs that differ between the two runs as nondeterministic.

After each step, rerun and compare against the baseline. Treat any difference as a bug unless intended; list intended changes for the report and work memory. Where an entry point requires GPUs, data, or external services and can't run locally, rely on its tests.

## 4. Refactoring rules

**Remove redundancy.** Delete dead code, constant fields/options, test-only production helpers, and compatibility paths (with their tests and docs); when a one-to-many relation becomes single, switch to the element type and remove loops and counters. Confine cleanup to production code; touch tests and analysis scripts only where a contract they depend on changed.

**Merge copied logic.** Consolidate duplicated logic—including repeated blocks inside larger functions—into the module owning its role and import it everywhere. When copies already differ, list the behavior change as intended and add a regression test so the paths stay unified.

**Divide code by role.** Apply `kmc-rules`' *Group directories by role* across scope: give each mapped role its own subpackage or module in `src/` (holding only that role's classes), move entry points into `scripts/` and workflow shell scripts into `examples/`, split mixed-role files, and update every import without leaving re-export shims.

## 5. Work in steps

1. Remove redundancy and merge copied logic.
2. Divide code by role.
3. At `full`, adopt all named dependencies and directories.
4. Apply `kmc-rules` across scope, judging each scanner signal against its rule instead of rewriting the pattern away.

Before moving files, present the module plan (roles, `old → new` moves, merges, removed contracts, added dependencies) and wait for user approval unless asked to proceed without one.

## 6. Verify

Run the linter and tests, compare every baseline run, rerun `kmc_scan.py --locations` and check remaining signals, and search the repository for stale module or symbol names.

## 7. Report

- Changes grouped by rule, with key `old → new` moves.
- Baseline comparison: matching entry points, intended changes, and entry points skipped with reasons.
- What was left untouched and why: lint-excluded, third-party, or repo-frozen code, conflicts with repository agent instructions (and which side was followed), and items needing user decision.
- Verification run, plus the work-memory entry and baseline directory recording it.
