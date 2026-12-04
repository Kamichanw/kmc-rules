---
name: kmc-refactor
description: >-
  Refactor existing research code to kmc-rules at the session's level: record a baseline run,
  apply the coding rules across the scope, remove redundancy, merge copied logic, group each
  directory by purpose, and at full move the code onto the standard stack and layout, checking
  that the baseline outputs don't change. Use for /kmc-refactor, or when the user asks to bring
  a repository or package in line with kmc-rules.
argument-hint: "[lite|full] [path]"
license: MIT
---

# kmc-refactor

Bring existing code in line with kmc-rules without changing what it computes. Follow every rule in the kmc-rules skill ([`../kmc-rules/SKILL.md`](../kmc-rules/SKILL.md)), and treat all code in scope as touched. The scanner it uses is `../kmc-rules/scripts/kmc_scan.py`, relative to this skill's directory; run it from the repository root.

## 1. Scope and level

- Refactor what the user names: a path, a package, or the whole repository. Nothing named: the whole repository.
- Use the level the user passes, then the session's kmc-rules level, then **lite**.
- Leave frozen and third-party code as it is: files the repository marks as frozen or excludes from linting, and code from other projects, which at full moves into `third_party/` unchanged. Package modules that new runs hash into their records are live code: refactor them, and new runs record the new hashes.
- If the worktree has uncommitted changes, ask before starting, so the refactor has a clean base to review and measure against.

## 2. Map the run

Read the README, configuration, entry points, and tests, and trace each run's lifecycle end to end: entry point and configuration, setup, the main stages, evaluation, outputs, and cleanup. Note the role each module plays, the contracts that cross modules, and the logic that appears in more than one place. Note also the files each stage writes and the stages that read them, the values a frozen protocol fixes, and the code that is loaded by path or looked up by name. Run `kmc_scan.py --locations` for the mechanical signals in scope, and add the ones that hold up to the work.

## 3. Record the baseline

Before changing code, run each entry point in scope on a tiny deterministic input: a fixed seed, a few samples, and the CPU where it works. Save what each run produces (metrics, output files or their hashes, and printed results) under `outputs/refactor/baseline-<commit>/`, named for the commit you start from, so the records can link it. Run each one twice: outputs that differ between the two runs are nondeterministic, so leave them out of the comparison.

After each step below, rerun the same commands and compare with the baseline. A difference is a bug to fix unless the refactor set out to change that behavior; list each intended change for the report and for work memory. Where an entry point can't run this way, such as one that needs GPUs, data, or services, rely on its tests.

## 4. Refactoring rules

**Remove redundancy.** Delete dead code; fields, serialized keys, and options whose value never changes; production code that only tests use; and compatibility paths, together with their tests and documentation. Confine redundancy cleanup to production code; change tests and analysis scripts only where a contract they depend on changed.

**Merge copied logic.** When several modules hold copies of the same logic, such as hashing, file I/O, a GPU query, or a worker loop, keep one in the module that owns its role and import it everywhere; copies drift. Look inside larger functions and methods too, by searching for each copy's distinctive calls. When copies already differ, the merge changes behavior for some caller: list it as an intended change, and add a test that fails if the paths split again.

**Divide code by role.** Apply kmc-rules' *Group each directory by purpose* to every directory in scope, and:

- Give each role from the map its own subpackage in `src/`, or a single module while it is small. A role's module or directory holds only that role's classes.
- Move entry points into `scripts/` and shell scripts that run a whole workflow into `examples/`, split files that mix roles, and update every import instead of leaving a re-export behind.

## 5. Work in steps

1. Remove redundancy and merge copied logic.
2. Divide code by role.
3. At full, move the code onto each dependency and directory the rules name.
4. Apply the coding rules to every file in scope, judging each scanner signal against its rule instead of rewriting the pattern away.

Each step leaves the code importable and the tests passing. Before moving files, show the module plan: the roles, the moves as `old → new`, the merges, the contracts you remove, and the dependencies you add. Wait for the user's go-ahead unless they asked you to proceed without one.

## 6. Verify

Run the linter and the tests, compare every baseline run, rerun `kmc_scan.py --locations` and check each signal left, and search code, messages, docstrings, tests, and docs for the old module and symbol names.

## 7. Report

- What changed, grouped by rule, with the main moves as `old → new`.
- The baseline comparison: the entry points whose outputs matched, the intended changes, and the entry points you couldn't run and why.
- What you left and why: frozen code, each conflict with the repository's own agent instructions and the side you followed, and changes that need the user's decision.
- The verification that ran, and the work-memory entry and baseline directory that record it.
