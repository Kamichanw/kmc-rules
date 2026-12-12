---
name: kmc-rules
description: >-
  Kamichanw's rules for Python codebases: configuration and boundary validation,
  thin entry points, fail-fast error handling, clean contracts and module layout,
  docstrings, testing, and run/project records. Use when writing or modifying
  Python code, running experiments or updating records, or switching kmc-rules
  levels.
argument-hint: "[lite|full|off]"
license: MIT
metadata:
  repository: https://github.com/Kamichanw/kmc-rules
  version: "0.1.0"
---

# Kamichanw's Python Codebase Rules

Apply these rules only to code and records your task changes, preserving unrelated uncommitted changes (moves/renames don't trigger rewrites; broader cleanup belongs to `kmc-refactor`). If `AGENTS.md` or `CLAUDE.md` conflicts with these rules, follow the repository and note the conflict.

Also follow [records.md](records.md) for cross-session long-running work or when touching `docs/` or `outputs/`.

## Levels

Precedence: user-named level (`/kmc-rules:kmc-rules full` or `"kmc-rules full"`) > hook-announced level > `kmc-rules level: <level>` in `AGENTS.md` or `CLAUDE.md` > **lite**. The level holds for the session until changed.

| Level | What applies |
|---|---|
| **off** | None of these rules. |
| **lite** (default) | Every rule on the repository's current stack: named dependencies or directories apply once present (otherwise apply the rule to existing equivalents); add them only where a rule says to at lite. |
| **full** | Every rule as written; use and add its named dependencies and directories where applicable. |

Keep an existing role-directory name (such as `config/` for `configs/`).

## Configuration and entry points

**Keep configuration in one place.** For complex or multi-variant experiments, use Hydra and keep tunable parameters in `configs/` as the single source of truth—no duplicated Python defaults or repeated YAML settings, and read artifact-owned metadata from the artifact. Otherwise, typed models and parameters may keep ordinary defaults.

**Read required values directly.** Missing required config or internal values must fail where read: access directly (`cfg.lr`, `row["id"]`) without `.get()`, `getattr(..., default)`, `or` fallbacks, or `Optional`. Concise defaults are fine for optional external state, cache init, or partial-setup `getattr(self, ...)` cleanup.

**Each layer does one job.** Keep reusable logic in `<pkg>/` (or `src/<pkg>/`) and entry points thin. Expose packaged CLIs via `[project.scripts]` and standalone scripts in `scripts/`; use Click for CLIs and Hydra (`hydra.utils.instantiate` / `_target_`) for complex configured experiments.

**Keep process-wide state at the entry point.** Only entry points modify env vars, `sys.path`, multiprocessing start methods, signal handlers, or framework globals (threads, determinism). Run one startup setup step after loading config and before importing backends that read those globals, and pass config explicitly.

**Keep environment variables in `.env`.** Load secrets, endpoints, and machine paths only at entry points via `load_dotenv` from a git-ignored `.env` beside a documented `.env.example`. Read required env vars without defaults (`${oc.env:NAME}` in Hydra); keep run options in config. At lite, applies when using `.env` or custom env vars; add `python-dotenv` only where needed.

**Validate once at the boundary, then trust the values.** Validate config on entry and external or inter-stage data on read (with Pydantic when on the stack), sharing one schema across writers and readers; pass validated objects internally and serialize at output boundaries. Prefer plain dataclasses for trusted internal state, raw collections or `kwargs` dicts for unstructured pass-through, and never wrap single primitives in models.

## Interfaces

**Keep one live version of each contract.** Do not add compatibility layers for legacy code or artifacts: update all callers and references and delete dead code, old signatures, aliases, legacy readers, and shims—reproduce history from git. If new code must consume an old artifact, rewrite or convert the artifact manually to the current schema instead of keeping legacy support in production code. Keep deprecation or migration paths only for published APIs with external callers.

**Name things for what they do.** Name symbols, modules, and schemas for their role rather than machine, run, or date labels. In Hydra code, name raw `DictConfig` `cfg` and validated config `config` (or `*_config`). Give peer components matching lifecycles, signatures, and error behavior without forcing unlike concepts into one abstraction.

**Order parameters by role:** on non-trivial entry points and APIs, order primary inputs, required dependencies, then keyword-only (`*`) options—without altering upstream or framework callback signatures.

## Code organization

**Organize modules and subpackages by role.** Give each module one semantic role: put code in the owning module (or a new module for a new role) rather than whichever file the task opened, and split multi-role modules or classes into focused collaborators. When a role or domain outgrows one module or spans several related modules (e.g., prefix-grouped `eval_runner.py`, `eval_metrics.py`), promote it into a subpackage (`<pkg>/<domain>/`). Keep both levels cohesive: don't shatter related code into tiny modules, and similarly avoid fragmented or over-nested subpackages (such as single-file subpackages or directories of trivial files)—form or nest a subpackage only when it groups multiple substantial modules.

**Keep shared utilities as leaf modules.** Place general-purpose helpers called across unrelated modules in a standalone module (e.g., `<pkg>/utils.py`), or split `<pkg>/utils/` by coarse capability areas (e.g., `io.py`, `text.py`) once each area is substantial, keeping uncategorized utilities in `<pkg>/utils/__init__.py`. Utility modules must be leaf modules: depend only on the standard library and third-party packages, never on business or domain code.

**Reuse before adding.** Store each fact once (derive rather than mirror), prefer native dependency facilities, and reuse existing helpers or setup/teardown mechanisms. Extract a shared helper or abstraction once a second real use clarifies a non-trivial contract—if reused logic is just a few simple lines with no shared invariant to keep in sync, prefer repeating it at each call site over coupling callers through a trivial helper.

**Avoid gratuitous indirection.** Inline trivial wrappers, forwarding functions, and pointless locals that add hops without clarifying intent. Keep class-specific helpers on the class (`@property` for cheap state-derived accessors).

**Mark visibility by production use.** Prefix internal helpers, class members, and internal subclass-only hooks with `_`, even when tests access them (excluding dataclass/Pydantic fields). Leave public APIs and library extension hooks unprefixed, and fully type-annotate public functions and methods.

**Import at module scope.** Use local imports only for a concrete reason (optional/heavy backends, circular imports, or entry-point imports after startup setup), and never put runtime-evaluated annotations (e.g., Pydantic fields or DI endpoints) under `TYPE_CHECKING`.

## Repository layout

**Group directories by role.** Split `<pkg>/`, `tests/`, and optional role directories into subdirectories once files serve distinct purposes and each group is substantial (`configs/` groups by config domain); create optional directories only when needed:

| Directory | Holds | Rules |
|---|---|---|
| `third_party/<source>/` | Git submodules or vendored external code | Record upstream URL, version, and local changes for vendored copies; exclude from linter; install and import by package name when packaged. |
| `assets/` | Checked-in read-only inputs (`docs/assets/` for docs) | Reference code-loaded assets in config by repo-relative path. |
| `examples/` | Runnable launch recipes and usage scripts | Never imported by `<pkg>/`, `scripts/`, or `tests/`. |

## Style and docstrings

**Format and lint with Ruff.** Use the repo's Ruff config or a 120-character line length. At lite, keep an existing formatter/linter and add Ruff only if none exists.

**Comment stages and non-obvious design.** For long functions (~30+ lines) with 3+ substantial logic blocks, summarize each block with a numbered comment (`# 1. Load the task population`). In code and config files (such as Hydra YAML or TOML), concisely explain custom configuration options and non-obvious design choices.

**Document the contract, not the implementation.** Give public classes, functions, methods, and complex private helpers concise Google-style docstrings: summary plus non-obvious `Args:`, `Returns:`, and `Raises:`—no step-by-step narration or transient details.

**Start each entry point with its usage.** Every CLI or script entry point (`scripts/` or `[project.scripts]`) opens with a module docstring (or shell header comment) stating what it does and a `Usage:` block with a complete typical command.

## Testing

**Test the contract, not the experiment settings.** Keep `tests/` fast and hermetic (no real `.env` or machine state). Test production code directly—no reimplemented logic, test-only production branches, or mocks decoupled from real public state. Assert behavior, not checked-in defaults, and smoke-test new entry points. At lite, keep an existing runner; otherwise use `pytest` and add `tests/` when writing tests.

**Run what you changed.** Run each changed entry point or stage past its first real step on a tiny input (`--help` isn't execution). When live runs are blocked by unavailable hardware, datasets, or services, run the relevant tests and report blocked checks separately from code failures.

## Failures

**Don't guard against your own code.** Trust validated types and internal invariants—let native exceptions propagate and delete redundant internal checks instead of replacing them with guards. Use explicit `raise` naming the bad value for external inputs or silent-corruption invariants (e.g., shape mismatches); reserve `assert` for type narrowing or unreachable states.

**Let failures surface.** Catch exceptions only for expected recovery types or mandatory cleanup; reserve `Exception`/`BaseException` for re-raising cleanup or top-level isolation boundaries. Resource allocators own cleanup and preserve active exceptions during teardown. Make external retries explicit and bounded, and never substitute dummy values for missing or invalid data.
