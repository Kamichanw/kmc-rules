---
name: kmc-refactor
description: >-
  Refactor existing Python code to follow kmc-rules without changing behavior: establish a
  baseline, deduplicate, organize by role, and at full adopt the standard dependencies and
  layout where applicable. Use for /kmc-refactor, or when asked to align a repository or
  package with kmc-rules.
argument-hint: "[lite|full] [path]"
license: MIT
---

# kmc-refactor

Bring existing code in line with `kmc-rules` without changing what it computes. Follow [`../kmc-rules/SKILL.md`](../kmc-rules/SKILL.md), treating all code in scope as touched.

## 1. Scope and level

- **Scope:** user-named path or package (default: whole repository).
- **Level:** `[lite|full]` argument > active `kmc-rules` level (default **lite** if `off` or unset).
- Leave lint-excluded, third-party, and repo-marked frozen files untouched (at `full`, move third-party code into `third_party/` unchanged).
- If there are uncommitted changes within the refactor scope, ask before starting so the refactor has a clean base to diff and measure against (preserve unrelated uncommitted changes outside scope).

## 2. Map the scope

Trace each entry point or public workflow in scope end to end to map module, subpackage, and class roles, cross-module contracts, boundary schemas, and duplicated logic. Optionally run `python3 <skill-dir>/../kmc-rules/scripts/kmc_scan.py --locations` (replacing `<skill-dir>` with this skill's directory) upfront to surface mechanical signals in scope.

## 3. Establish a baseline

Before editing, capture a behavior baseline using the test suite and lightweight CLI/API smoke checks—or, for runnable batch entry points, a tiny fixed-seed run saved to a temporary directory (cleaned up afterward). Re-verify against the baseline after major steps, and note any intended behavior changes for the report.

## 4. Plan and execute

If structural changes are needed, present the plan (roles, `old → new` moves, merges, removed contracts, added dependencies) and wait for user approval unless asked to proceed directly.

Execute incrementally, keeping tests passing and baseline behavior intact:

1. Consolidate non-trivial duplicated logic and trim dead internal code (tighten unnecessary one-to-many generalizations when only one real case exists; when unifying diverging copies, note the intended behavior change and add a regression test).
2. Reorganize modules, subpackages, and classes by role (promoting multi-module domains into subpackages, keeping shared utilities as leaf modules, and merging overly fragmented modules or subpackages).
3. At `full`, adopt the standard dependencies and layout where applicable (keeping `src/<pkg>/` when already used).
4. Apply the remaining `kmc-rules` sections across scope.

## 5. Verify

Run the linter, tests, and baseline comparison, and search for orphans using former symbol names and concepts after renames or removals. Separate code failures from unavailable hardware, datasets, services, or dependencies. Run the scanner from the repository root as a final sanity check—treat signals as review prompts, not counters to zero out:

```sh
python3 <skill-dir>/../kmc-rules/scripts/kmc_scan.py --locations
python3 <skill-dir>/../kmc-rules/scripts/kmc_scan.py --records   # when docs/work-memory/, docs/status.md, or outputs/ are in scope
```

## 6. Report

- Summary of changes and key `old → new` moves.
- Baseline comparison: matching runs/tests, intended changes, and skipped checks with reasons.
- Skipped or deferred items, conflicts with repository instructions, and open decisions.
- Verification run, plus any updated records (`docs/work-memory/` and `docs/status.md` when part of cross-session work).
