---
name: kmc-rules
description: >-
  Kamichanw's rules for Python research codebases: Hydra configuration behind Click entry
  points, Pydantic validation, interface changes, code layout, docstrings and pytest tests,
  experiment outputs under outputs/, and dated records in docs/work-memory/. Use when
  implementing or changing research code, or when running experiments and recording their
  results. Levels: off, lite (default), full. Commands: kmc-review, kmc-refactor, kmc-gain.
argument-hint: "[lite|full|off]"
license: MIT
metadata:
  repository: https://github.com/Kamichanw/kmc-rules
  version: "0.1.0"
---

# Kamichanw's Research Codebase Rules

Keep the experiment configurable, the implementation direct, and the evidence traceable.

Apply these rules to the code and records the task touches, and leave the rest of the repository as it is. Code you only move or rename gets mechanical fixes: references to its old names, and the docstrings and messages the move made stale. Reorganizing code the task doesn't need belongs to `kmc-refactor`. When the repository's own agent instructions, such as `AGENTS.md` or `CLAUDE.md`, conflict with these rules, follow the repository and name the conflict in your report.

Start where the task changes something:

- **Entry point:** trace configuration → CLI → implementation.
- **Interface change:** start at the contract and its consumers.
- **Run, analysis, or handoff:** read [records.md](records.md), which says where outputs and findings go.

## Levels

Use the level the user names, as the skill's argument (`/kmc-rules:kmc-rules full`) or in a message ("kmc-rules full"). Otherwise use the session's level: the one the kmc-rules hook announced, or the one a `kmc-rules level: <level>` line in the repository's `AGENTS.md` or `CLAUDE.md` sets. Otherwise use **lite**. The level holds for the session, commands included, until the user names another one or says "kmc-rules off".

| Level | What applies |
|---|---|
| **off** | None of these rules. |
| **lite** (default) | Every rule, on the repository's current stack. A requirement that names a dependency or directory applies once the repository has it; until then, apply the rest of the rule to what the repository uses instead, such as its config files, command-line parser, or output directory. Add a dependency or directory only where a rule says to add it at lite. |
| **full** | Every rule as written: the code you write uses each dependency and directory the rules name, and you add those the repository lacks. |

When the repository already has a directory for a role under another name, such as `config/` for `configs/`, use it.

## Configuration and entry points

**Experiment settings live in `configs/`.** Any value an experimenter could change between runs is configuration, including budgets, sample counts, thresholds, and file names, even when the current study holds it fixed. Give it one default, in the checked-in configuration, and don't repeat it in Python fields, parameters, literals, or fallbacks. Read a value that a frozen artifact records from that artifact, instead of mirroring it to compare against. A field whose type or validator admits a single value, such as a one-value `Literal`, is a constant: remove it. Code that serves developers or other components, rather than experiments, may take ordinary defaults.

**Read required values directly.** A missing required field fails where it is read: no `get`, `getattr`, `or`, conditional default, or optional type. Moving a default into YAML doesn't fix a fallback; remove the second source. Name the raw `DictConfig` `cfg` and validated configuration `config`, or `*_config` when several are in scope, and use these names for nothing else.

**Each layer does one job.** Entry points live in `scripts/` and use Click for commands and the options that aren't configuration; implementation lives in `src/`; Hydra composes the configuration and applies overrides. Each configuration value has one way in, the Hydra override, and no Click option beside it. Build objects whose class the configuration chooses, Pydantic configuration models included, with `hydra.utils.instantiate` on their `_target_`.

**Keep process-wide state at the entry point.** Only entry points change environment variables, `sys.path`, the multiprocessing start method, signal handlers, and framework globals such as thread counts and determinism flags. They do it in one function that runs before backends are imported, keep values the caller already set, and pass the settings to child processes explicitly. Library code takes configuration as parameters, not through module globals, context variables, or accessor functions, and imports code from the package, not through `runpy`, `exec`, or `sys.path`.

**Keep environment variables in `.env`.** Credentials, service endpoints, and machine-specific paths go in a git-ignored `.env` that entry points load with `load_dotenv`, beside a checked-in `.env.example` that lists each variable and what uses it. Configuration reads them with `${oc.env:NAME}`, without a default. Run options such as output directories and deadlines are configuration, not environment variables. At lite, this rule applies once the code reads environment variables; add python-dotenv if it is missing.

**Validate once at the boundary, then trust the values.** Validate configuration with Pydantic as it enters the program, and external data where it is read: API responses, and files, including those one stage writes and a later stage reads, through one model that the writer and the readers share. Express ranges and closed sets in the model with `Field` constraints, `Literal` types, or validators. Past the boundary, don't re-check, cast, or fall back on validated values; convert types only at untyped boundaries or where an API needs another representation.

**Choose the simplest data shape.**

- Primitive settings: plain Python types, not one-off models or named `Annotated` aliases.
- Values you only collect, replay, or render: lists and dicts.
- A few closely related values without an invariant, such as a pair of bounds: separate values or a tuple.
- Data that needs validation, serialization, or derived behavior: a Pydantic model.
- Trusted internal state, such as coupled mutable state or resource leases: a dataclass.
- Arguments passed straight to one third-party constructor: a `*_kwargs` mapping, until the group needs validation, gains consumers, or has structure that a mapping would hide.

## Interfaces

**Keep one live version of each contract.** When you replace an interface, update every caller and remove the old signature, CLI form, alias, schema reader, migration, or shim. Then search code, messages, docstrings, tests, and docs for the old names, access patterns (such as `obj["key"]` after a dict becomes a model), flags, and file names. Reproduce historical results from the commit that produced them, named in the records, not from old readers kept in the live tree. When a one-to-many relation becomes exactly one, switch to the element type and remove the loops, counters, and variability tests along the path. When your change leaves a field, serialized key, or option with a single value, or production code that only tests use, remove it.

**Name things for what they do.** Use precise domain or upstream terms, not catch-alls such as `process` or `handle`, or project-specific abbreviations. Keep hardware, host, and date names out of identifiers, module names, output files, and schema IDs. Name a member for the role it plays for its owner. Components with the same role get the same structure: ownership, lifecycle, method names, argument meaning, return shape, and error behavior. Where they really differ, make the difference visible in the name or the interface.

**Order parameters by role:** primary inputs, then required dependencies, then options.

- What the call works on, such as data, dependencies, and sizes, is positional-or-keyword, and callers pass it positionally.
- Execution options such as seeds, flags, and limits are keyword-only, even when required.
- Keep upstream signatures as they are, unused callback parameters included, and don't add placeholder defaults or wrappers to make an ordering legal.

**Return one result.** A function that returns several unrelated values is doing several jobs: split it. When the values form one result with named parts, return a class if the repository has several outputs with that meaning, and a dict otherwise. Keep tuples for closely related values and for contracts that need them, such as an upstream signature.

## Code organization

**Put new code where its role lives:** in the module that owns that role, or a new module for a new role, not in whichever file the task opened.

**Reuse before adding.** Search the package for a helper before writing one, and use the repository's setup and teardown mechanisms, such as context managers and framework hooks, instead of parallel ones. When a second workflow starts using a module, rename it for the shared role and remove the branches and checks that belong to one consumer; consumers don't fake inputs to satisfy it. Name an expression you repeat. Extract an abstraction only once a second real use shows the shared contract.

**Inline single-use code.**

- Inline a local used once, unless it names a phase or invariant, keeps an expression readable or within the line limit, avoids recomputation, or pins a value that could change between reads.
- Inline a short private helper with one caller, unless it is a callback, hook, context manager, decorator, or substantial algorithm.
- Nest a helper inside its only consumer, without an underscore, when it is a closure, recursive, or called there several times. Keep a single-consumer helper at module scope only when it is a substantial algorithm, a decorator, a context manager, or a framework hook.

**Keep class-specific helpers on the class.** A cheap value derived from instance state is a property, and a helper that needs no instance state is a static or class method called through `self`. Independent algorithms, computations over several peer objects, and parsers that run before the object exists go at module scope with an underscore. When a computation needs only a raw field, use the field instead of building a rich object to reach a property.

**Mark visibility by production use.** Prefix class internals, subclass-only extension points, and module-level names that no other module imports with an underscore, even when tests use them. A member is external when another class, module function, or file reads it; dataclass and Pydantic fields stay unprefixed. Annotate every parameter and the return type of a public function.

**Lay out code in reading order.** In a class: fields, construction, state properties, then workflows in lifecycle order through cleanup. Entry points come before hooks, callers before callees, and shared helpers last; paired operations and overloads stay together, and parallel components keep the same order.

**Import at module scope**, except for initialization order, backend selection, an unavoidable cycle, or measured startup cost. Put annotation-only imports under `TYPE_CHECKING`; types used at runtime, Pydantic field types included, need normal imports.

## Style

- Format and lint with Ruff, using the repository's configuration or a 120-character line length. At lite, add Ruff only when the repository has no formatter or linter, and keep the one it uses, such as Black or Flake8.
- Bind unused unpacked positions to `_` and unused tails to `*_`.
- Use an assignment expression only when the value is consumed at once and the binding makes control flow clearer.
- Keep module docstrings to the file's purpose.
- Number the major stages of long workflow functions (`# 1. Load the task population`). In long modules or classes, mark only major groups, with a three-line divider at the group's indentation:

```python
# ------------------------------------------------------------------
# Checkpointing
# ------------------------------------------------------------------
```

## Docstrings and tests

**Document the contract, not the implementation.** Give public functions and classes, and complex private ones, a docstring in the style of Hugging Face TRL: a short summary, then how a caller uses it. List parameters under `Args:` (constructor parameters in the class docstring), meaningful return values under `Returns:`, and exceptions a caller should handle under `Raises:`, covering accepted inputs, shapes, and observable behavior. Add `Notes:` only for caveats that affect usage and `Example:` only for a call that isn't obvious. Leave out algorithm steps, experiment measurements, and explanations of other components.

```python
def sample_task_ids(dataset: Dataset, num_tasks: int, *, seed: int) -> list[str]:
    """Sample task IDs uniformly without replacement.

    Use this to fix the evaluation population before allocating workers; the same
    seed and dataset always return the same IDs.

    Args:
        dataset: Tasks to sample from. Each row needs a `task_id` field.
        num_tasks: Number of IDs to return, at most `len(dataset)`.
        seed: Seed for the sampler.

    Returns:
        Task IDs in sampling order.
    """
```

**Test the contract, not the experiment settings.** Tests live in `tests/` and run with pytest. Keep each one small, fast, and hermetic: tiny fixtures, paths under `tmp_path`, and no reads of the developer's `.env` or machine state. Pass the few configuration values a test needs explicitly, and assert behavior, not the current values of checked-in experiment configs. Don't test guards, constant fields, or old readers that these rules remove. At lite, this rule applies once the task writes tests or the repository has tests or uses pytest; add pytest and `tests/` if they are missing.

**Run what you changed.** Before calling a change done, run each changed entry point and stage past its first real step on a tiny input; `--help` runs none of it.

## Failures, logging, and performance

**Don't guard against your own code.** Trust the values your functions produce, the types their annotations promise, and the invariants their producers establish: access values directly and let the native exception propagate. Check only external input and drift between components that would otherwise run silently with wrong results, such as hashes of frozen inputs or identity checks across processes. Put identities of your own math in tests, not in runtime checks. Raise an exception for each check that stays: `assert` disappears under `python -O`.

**Let failures surface.** Catch an exception only to run a defined recovery or mandatory cleanup. Retries of failed requests to external services are explicit and counted. Never substitute another value for a missing or invalid required input or measurement.

**Log what informs a decision:** task performance, system behavior, and runtime, not bookkeeping that progress, configuration, or core metrics already give. Write lower-priority diagnostics to local files. Library code logs through loguru, or through a module-level `logging` logger when the repository doesn't have loguru; scripts may print results meant for the user.

**Record and save only what something reads.** Before adding a field to a result, receipt, metric, or schema, or saving an artifact such as a checkpoint, cache, or intermediate tensor, name the code, analysis, report, resumed run, or run record that reads it. Don't write a field or artifact without one, and remove those whose last reader is gone.

**Keep optimizations that pay off on real workloads.** Keep batching or vectorization only when its measured gain on a realistic workload exceeds noise, and remove modes that don't. Time code with the repository's profiling decorators or context managers, adding one context manager if it has none, instead of scattered timers.
