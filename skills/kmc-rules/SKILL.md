---
name: kmc-rules
description: >-
  Kamichanw's rules for Python research codebases: Hydra configuration behind Click entry
  points, Pydantic validation, interface changes, code layout, docstrings and pytest tests,
  experiment outputs under outputs/, and dated records in docs/work-memory/. Use when
  implementing or changing research code, or running experiments and recording results.
argument-hint: "[lite|full|off]"
license: MIT
metadata:
  repository: https://github.com/Kamichanw/kmc-rules
  version: "0.1.0"
---

# Kamichanw's Research Codebase Rules

Apply these rules only to code and records the task touches; moved or renamed code gets only mechanical fixes (stale references, docstrings, and messages), and unrelated reorganization belongs to `kmc-refactor`. If repository instructions (`AGENTS.md` or `CLAUDE.md`) conflict with these rules, follow the repository and note the conflict in your report.

When running experiments, changing run-directory code, writing to `outputs/` or `docs/`, or making breaking output, schema, environment-variable, override, asset, or `third_party/` changes, also follow [records.md](records.md).

## Levels

Precedence: user-named level (`/kmc-rules:kmc-rules full` or `"kmc-rules full"`) > hook-announced level > a `kmc-rules level: <level>` line in `AGENTS.md` or `CLAUDE.md` > **lite**. The level holds for the session, commands included, until changed.

| Level | What applies |
|---|---|
| **off** | None of these rules. |
| **lite** (default) | Every rule on the repository's current stack: named dependencies or directories apply once present (otherwise apply the rule to their existing equivalents); add them only where a rule says to at lite. |
| **full** | Every rule as written; use and add any named dependency or directory. |

If the repository already uses another name for a role directory (such as `config/` for `configs/`), use it.

## Configuration and entry points

**Experiment settings live in `configs/`.** Any value an experimenter could change between runs—budgets, sample counts, thresholds, file names—is configuration, even if held fixed in the current study. Give it one default in checked-in configs, never repeated across config files or in Python fields, parameters, or literals. Read values owned by an input artifact or checkpoint from it—don't mirror them in config. Remove single-value config fields (such as a one-value `Literal` or a tuple of them). Code serving developers or non-experiment utilities (never experiment settings) may use ordinary defaults.

**Read required values directly.** Missing required values—from configuration or internal data—must fail where read: no `.get()`, `getattr(..., default)`, `or`, `None`-fallback, or `Optional` types.

**Each layer does one job.** Entry points live in `scripts/` using Click for commands and non-config options; implementation lives in `src/`; Hydra composes configuration. Each config value enters only through Hydra overrides. Instantiate config-selected classes (including Pydantic configs) with `hydra.utils.instantiate` via `_target_`.

**Keep process-wide state at the entry point.** Only entry points modify environment variables, `sys.path`, multiprocessing start methods, signal handlers, or framework globals (thread counts, determinism flags). Each command and child-process target calls one setup function right after loading config—preserving caller-set values, or raising if one conflicts with a required setting—then imports backend modules; library code never calls setup. Pass configuration to library code and child processes explicitly as parameters (no globals, contextvars, or config accessors), and import package code with normal imports (no `runpy`, `exec`, `sys.path`, or path loading, except one loader for repo-frozen code: hash-checked source copies a run loads from a recorded location; a run uses either the frozen or the live copy of a module, never both).

**Keep environment variables in `.env`.** Credentials, service endpoints, and machine-specific paths live in a git-ignored `.env` loaded by entry points via `load_dotenv`, beside a checked-in `.env.example` documenting each variable and its consumer. Config reads them with `${oc.env:NAME}` without defaults. Run options (output directories, deadlines) are configuration, not environment variables. Don't branch on hostnames, user IDs, or GPU model names. At lite, applies once the code reads environment variables; add `python-dotenv` if missing.

**Validate once at the boundary, then trust the values.** Validate configuration on entry and external data on read (API responses, files, including stage-to-stage and hash-checked artifacts) with Pydantic. Stage-to-stage files get one shared model defined beside the writer and used by every reader. Encode ranges and closed sets with `Field` constraints, `Literal`, or validators (keeping single-value `Literal`s on read schemas as checks). Past the boundary, trust validated values without re-checking or redundant casting (convert only when an API requires another type).

**Choose the simplest data shape.** Don't wrap primitives in one-off models or named `Annotated` aliases; use a `*_kwargs` dict for arguments passed straight to one third-party constructor until it needs validation or gains consumers.

## Interfaces

**Keep one live version of each contract.** When replacing an interface, update every caller (including dynamic lookups) and delete the old signature, CLI form, alias, schema reader, migration, or shim; reproduce historical results from their git commit, not legacy readers. Search code, configs, messages, docstrings, tests, docs, `.env.example`, and `examples/` for stale names, access patterns, flags, environment variables, and file names. Delete code left with no production caller.

**Name things for what they do.** Use precise domain or upstream terms (no catch-alls like `process`/`handle` or project-specific abbreviations), with one name per concept and one meaning per name across the repository. Keep hardware, host, and date names out of identifiers, module names, output files, and schema IDs. Name raw `DictConfig` `cfg` and validated configuration `config` (or `*_config` when several are in scope), and use those names for nothing else. Give peer components with the same role matching lifecycles, method names, signatures, return shapes, outputs, and error behavior.

**Order parameters by role:** primary inputs, then required dependencies, then keyword-only (`*`) execution options such as seeds, flags, and limits (even when required). Never alter upstream or framework callback signatures.

**Return one result.** Split functions returning unrelated values; use a class or dict for a multi-part result, keeping tuples for closely related values or upstream contracts.

## Code organization

**Put new code where its role lives:** in the module that owns that role, or a new module for a new role, not in whichever file the task opened.

**Reuse before adding.** Search the package for existing helpers and reuse the repository's setup/teardown mechanisms (context managers, framework hooks) before adding parallel ones. When sharing a module across workflows, rename it for the shared role and keep consumer-specific branches out. Store each fact once: derive values from their owner instead of mirroring them. Extract an abstraction only once a second real use shows the shared contract.

**Inline single-use code.** Inline trivial single-use locals unless needed for readability, line length, avoiding recomputation, or pinning mutable state. Inline single-call private helpers (unless listed below); nest multi-call, recursive, or closure helpers inside their sole caller. Keep a single-caller helper at module scope only when it is a callback, framework hook, decorator, context manager, or substantial algorithm.

**Keep class-specific helpers on the class.** Put a class-specific helper needing no instance state on the class as a `@staticmethod` or `@classmethod` called through `self`.

**Mark visibility by production use.** Prefix class internals, subclass-only extension points, and module-level names not imported by another module with `_`, even when tests use them (dataclass and Pydantic fields stay unprefixed). Annotate every parameter and the return type of public functions.

**Lay out code in reading order.** Order top-down: public entry and callers before callees, paired operations together, and shared helpers last. In classes: fields, construction, properties, then lifecycle workflows through cleanup.

**Import at module scope**, except for backend selection, an unavoidable cycle, measured startup cost, or entry-point imports that must run after process setup; comment the reason on every local import. Put annotation-only imports under `TYPE_CHECKING`, except types evaluated at runtime (such as Pydantic fields).

## Repository layout

**Group directories by role.** Split `src/`, `scripts/`, `configs/`, `tests/`, `assets/`, and `examples/` by role or workflow once files serve distinct purposes, and split a group further only when each part is substantial (`configs/` and `tests/` by their own categories, not mirroring `src/`); don't name groups after one experiment, dataset, or machine. Create the optional directories below only when needed (at lite and full):

| Directory | Holds | Rules |
|---|---|---|
| `third_party/<source>/` | External code: git submodules or vendored copies | Pin submodule commits; record upstream URL, version, and local changes for vendored copies (in-place edits allowed); exclude from linter; install and import by package name. |
| `assets/` | Checked-in read-only project inputs (prompt templates, label maps, static files; docs may use `docs/assets/` for their own static files) | Reference code-loaded assets in config by repo-relative path. |
| `examples/` | Runnable end-to-end launch recipes and shell scripts calling `scripts/` with Hydra overrides | Don't duplicate config defaults; never imported by `src/`, `scripts/`, or `tests/`. |

## Style

- Format and lint with Ruff using the repository's config or a 120-character line length. At lite, keep an existing formatter/linter (e.g., Black or Flake8) and add Ruff only if none exists.
- Number major stages of long workflow functions (e.g., `# 1. Load the task population`).

## Docstrings and tests

**Document the contract, not the implementation.** Give public classes/functions and complex private ones a Google-style docstring: short summary, caller usage, `Args:` (constructor parameters on the class; dict parameters list the keys read or become a model), `Returns:`, and `Raises:` for exceptions callers handle. Omit implementation steps, experiment measurements, and descriptions of other components.

**Start each entry point with its usage.** Every entry point in `scripts/` opens with a module docstring (or header comment in shell scripts) stating what it does and a `Usage:` block with at least one complete typical command. Other module docstrings state only the file's purpose.

**Test the contract, not the experiment settings.** Tests live in `tests/` and run with pytest. Keep them small, fast, and hermetic: tiny fixtures, `tmp_path`, `monkeypatch` for process state, and no reads of real `.env` (even indirectly via `load_dotenv`) or machine state. Call production code directly—never reimplement production logic in tests or add production helpers just for tests. Pass needed config values explicitly and assert behavior, not checked-in experiment defaults. At lite, applies when writing or having tests; add `pytest` and `tests/` if missing.

**Run what you changed.** Before calling a change done, run each changed entry point and stage past its first real step on a tiny input; `--help` runs none of it.

## Failures and logging

**Don't guard against your own code.** Trust values, types, and invariants your own code produces; access directly and let native exceptions propagate. Put identities of your own math in tests, not runtime checks. Check only external input and cross-boundary drift (e.g., file, queue, or process mismatches that would silently produce wrong results). Triage each `assert` or guard individually: keep external/drift checks as explicit `raise` naming the bad value (since `python -O` strips `assert`), and delete internal ones—don't mechanically rewrite every `assert` into `if not ...: raise` or a `require()` helper.

**Let failures surface.** Catch exceptions only for defined recovery or mandatory cleanup. Retries of external services must be explicit and counted. Never substitute dummy values for missing or invalid measurements.

**Log what informs a decision:** task performance, system behavior, and runtime—not redundant bookkeeping. Library code logs via `loguru` (or module-level `logging` when `loguru` isn't installed); scripts may print user-facing results.

**Record and save only what something reads.** Write a result field or saved artifact only if code, analysis, resume, or [records.md](records.md)'s run record reads it ("kept for review" doesn't count); remove fields and artifacts whose last reader is gone.
