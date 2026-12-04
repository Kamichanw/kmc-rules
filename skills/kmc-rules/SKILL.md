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

Apply these rules to the code and records the task touches, and leave the rest of the repository as it is. Code you merely move or rename gets only mechanical fixes: references to its old names, and the docstrings and messages the move made stale. Reorganizing code the task doesn't need belongs to `kmc-refactor`. When the repository's own agent instructions, such as `AGENTS.md` or `CLAUDE.md`, conflict with these rules, follow the repository and name the conflict in your report.

When the task runs experiments, changes code that creates run directories, or writes to `outputs/` or `docs/`, also follow [records.md](records.md), which says where outputs and findings go.

## Levels

Use the level the user names, as the skill's argument (`/kmc-rules:kmc-rules full`) or in a message ("kmc-rules full"). Otherwise use the session's level: the one the kmc-rules hook announced, or the one a `kmc-rules level: <level>` line in the repository's `AGENTS.md` or `CLAUDE.md` sets. Otherwise use **lite**. The level holds for the session, commands included, until the user names another one.

| Level | What applies |
|---|---|
| **off** | None of these rules. |
| **lite** (default) | Every rule, on the repository's current stack. A requirement that names a dependency or directory applies once the repository has it; until then, apply the rest of the rule to what the repository uses instead, such as its config files, command-line parser, or output directory. Add a dependency or directory only where a rule says to add it at lite. |
| **full** | Every rule as written: the code you write uses each dependency and directory the rules name, and you add those the repository lacks. |

When the repository already has a directory for a role under another name, such as `config/` for `configs/`, use it.

## Configuration and entry points

**Experiment settings live in `configs/`.** Any value an experimenter could change between runs is configuration, including budgets, sample counts, thresholds, and file names, even when the current study holds it fixed. Give it one default, in the checked-in configuration, and don't repeat it in another config file or in Python fields, parameters, or literals; after moving a value into configuration, search the package for its literal. A value that a frozen artifact fixes, such as a protocol's sample counts, belongs to that artifact: read it from there wherever it is used, and don't also configure it or mirror it to compare against. A configuration field whose type or validator admits a single value, such as a one-value `Literal` or a tuple of them, is a constant: remove it. Code that serves developers or other components, rather than experiments, may take ordinary defaults.

**Read required values directly.** A missing required value fails where it is read: no `get`, `getattr`, `or`, conditional expression such as `x if x is not None else y`, or optional type such as `float | None`, whether the value comes from configuration or from data your code wrote. A default equal to the expected value hides a missing key: `row.get("split", "test") == "test"` passes without one. Moving a default into YAML doesn't fix a fallback; remove the second source.

**Each layer does one job.** Entry points live in `scripts/` and use Click for commands and the options that aren't configuration; implementation lives in `src/`; Hydra composes the configuration. Each configuration value has one way in, the Hydra override. Build objects whose class the configuration chooses, Pydantic configuration models included, with `hydra.utils.instantiate` on their `_target_`.

**Keep process-wide state at the entry point.** Only entry points change environment variables, `sys.path`, the multiprocessing start method, signal handlers, and framework globals such as thread counts and determinism flags. Each command and each child-process target calls one setup function as soon as its configuration is loaded, then imports the modules that load backends; library code never calls setup back. Setup keeps values the caller already set, and where the protocol requires a value, it raises when the caller set another one. Pass the settings to child processes explicitly. Library code takes configuration as parameters, not through module globals, context variables, or accessor functions, and imports the package's code with import statements, not through `runpy`, `exec`, path loading, or `sys.path`; frozen code is the one exception (*Keep frozen code apart from live code*).

**Keep environment variables in `.env`.** Credentials, service endpoints, and machine-specific paths go in a git-ignored `.env` that entry points load with `load_dotenv`, beside a checked-in `.env.example` that lists each variable and what uses it. Configuration reads them with `${oc.env:NAME}`, without a default. Run options such as output directories and deadlines are configuration, not environment variables. Don't gate code on hostnames, user IDs, or GPU model names. At lite, this rule applies once the code reads environment variables; add python-dotenv if it is missing.

**Validate once at the boundary, then trust the values.** Validate configuration with Pydantic as it enters the program, and external data where it is read: API responses, and files, including those one stage writes and a later stage reads. Such a file gets one model, defined beside its writer and used by every reader, so find each reader before you call it done; a matching hash proves a file's identity, not its shape. Parse structured text, such as a tool's CSV output, with a parser or the library's API instead of splitting strings. Express ranges and closed sets in the model with `Field` constraints, `Literal` types, or validators; on a model of data you read, a one-value `Literal` such as `passed: Literal[True]` is a check, so keep it. Past the boundary, don't re-check, cast, or fall back on validated values; convert types only at untyped boundaries or where an API needs another representation.

**Choose the simplest data shape.**

- Primitive settings: plain Python types, not one-off models or named `Annotated` aliases.
- Values you only collect, replay, or render: lists and dicts.
- A few closely related values without an invariant, such as a pair of bounds: separate values or a tuple.
- Data that needs validation, serialization, or derived behavior: a Pydantic model.
- Trusted internal state, such as coupled mutable state or resource leases: a dataclass.
- Arguments passed straight to one third-party constructor: a `*_kwargs` mapping, until the group needs validation, gains consumers, or has structure that a mapping would hide.

## Interfaces

**Keep one live version of each contract.** When you replace an interface, update every caller, including those that load a module by path or look a name up with `getattr`, and remove the old signature, CLI form, alias, schema reader, migration, or shim. Then search code, messages, docstrings, tests, docs, `.env.example`, and `examples/` for the old names and concepts, access patterns (such as `obj["key"]` after a dict becomes a model), flags, environment variables, and file names. Renaming an output file, schema ID, or environment variable, or dropping an override, breaks the runs and launchers that still use it: record the change in work memory. Reproduce historical results from the commit that produced them, named in the records, not from old readers kept in the live tree. When a one-to-many relation becomes exactly one, switch to the element type and remove the loops, counters, and variability tests along the path. When your change leaves a field, serialized key, or option with a single value, or leaves code with no production caller, remove it.

**Keep frozen code apart from live code.** Frozen code is a copy of a source file that a run loads from its recorded location, checked by hash. Load it through one loader, and let a run call either the frozen copy of a module or the live one, never both. Validate what you pass into frozen code instead of relying on its `assert`s.

**Name things for what they do.** Use precise domain or upstream terms, not catch-alls such as `process` or `handle`, or project-specific abbreviations. Give each concept one name across the repository and each name one meaning: search for synonyms before naming something, and don't let `output_dir` name an input in one model and an output in another. Keep hardware, host, and date names out of identifiers, module names, output files, and schema IDs. Name the raw `DictConfig` `cfg` and validated configuration `config`, or `*_config` when several are in scope, and use these names for nothing else. Name a member for the role it plays for its owner. Components with the same role get the same structure: ownership, lifecycle, method names, argument meaning, return shape, error behavior, and the receipts they write when they succeed or fail. Where they really differ, make the difference visible in the name or the interface.

**Order parameters by role:** primary inputs, then required dependencies, then options.

- What the call works on, such as data, dependencies, and sizes, is positional-or-keyword, and callers pass it positionally.
- Execution options such as seeds, flags, and limits are keyword-only, even when required.
- Keep upstream signatures as they are, unused callback parameters included, and don't add placeholder defaults or wrappers to make an ordering legal.

**Return one result.** A function that returns several unrelated values is doing several jobs: split it. When the values form one result with named parts, return a class if the repository has several outputs with that meaning, and a dict otherwise. Keep tuples for closely related values and for contracts that need them, such as an upstream signature.

## Code organization

**Put new code where its role lives:** in the module that owns that role, or a new module for a new role, not in whichever file the task opened.

**Reuse before adding.** Search the package for a helper before writing one, including logic inside larger functions, and use the repository's setup and teardown mechanisms, such as context managers and framework hooks, instead of parallel ones. When a second workflow starts using a module, rename it for the shared role and remove the branches and checks that belong to one consumer; consumers don't fake inputs to satisfy it. Name an expression you repeat, and store each fact once: derive a value from its owner instead of mirroring it in another field. Extract an abstraction only once a second real use shows the shared contract.

**Inline single-use code.**

- Inline a local used once, unless it names a phase or invariant, keeps an expression readable or within the line limit, avoids recomputation, or pins a value that could change between reads.
- Inline a private helper with one call site, unless it is a callback, framework hook, context manager, decorator, or substantial algorithm.
- Nest a helper with one caller inside that caller, without an underscore, when it is a closure, recursive, or called there several times. Keep a helper with one caller at module scope only when it is a callback, framework hook, context manager, decorator, or substantial algorithm.

**Keep class-specific helpers on the class.** A cheap value derived from instance state is a property, and a helper that needs no instance state is a static or class method called through `self`. Independent algorithms, computations over several peer objects, and parsers that run before the object exists go at module scope. When a computation needs only a raw field, use the field instead of building a rich object to reach a property.

**Mark visibility by production use.** Prefix class internals, subclass-only extension points, and module-level names that no other module imports with an underscore, even when tests use them. A member is external when another class, module function, or file reads it; dataclass and Pydantic fields stay unprefixed. Annotate every parameter and the return type of a public function.

**Lay out code in reading order.** In a class: fields, construction, state properties, then workflows in lifecycle order through cleanup. A workflow's public method comes before its hooks, callers before callees, and shared helpers last; paired operations and overloads stay together, and parallel components keep the same order.

**Import at module scope**, except for backend selection, an unavoidable cycle, measured startup cost, or, in an entry point, modules that must load after process setup. Give each local import its reason in a comment. Put annotation-only imports under `TYPE_CHECKING`; types used at runtime, Pydantic field types included, need normal imports.

## Repository layout

**Group each directory by purpose.** Don't pile files that serve different workflows or stages into one undifferentiated directory. Within `src/`, `scripts/`, `configs/`, `tests/`, `assets/`, and `examples/`, group files into subdirectories or modules by what they are for, choosing the division that fits each directory; lifecycle stages such as data preparation, training, evaluation, and analysis are one option. Group `configs/` and `tests/` by their own categories rather than copying the layout of `src/`. Name each group for its role, not for one experiment, dataset, or machine. Split a directory only when it holds files of several kinds, and split a group further only when each part is substantial on its own. `outputs/` and `docs/` keep the layout [records.md](records.md) gives them, and each source in `third_party/` keeps its upstream layout.

**Keep code and files from other projects in `third_party/`.** A git submodule, a vendored copy, or a downloaded resource such as a dataset or model checkpoint goes there when it comes from another repository or organization, one subdirectory per source; nothing this project writes goes there. Record where each one came from: a submodule pins its commit, a vendored copy keeps its source URL and version in a file in its directory, and a download is git-ignored and fetched by a checked-in script that names its source URL and version. Don't edit these files in place: change a submodule in its fork and bump the pin, and replace a vendored copy or a download with a newer upstream version. Import third-party code by its package name after installing it, never through a path or `sys.path`, and let configuration name the path of each resource the code reads. These rules don't apply inside `third_party/`; exclude it from the linter. Updating a source changes what runs compute: record the update in work memory.

**Keep the project's static files in `assets/`.** Files the project provides that code or docs read and nothing writes: images for the README and docs, and inputs that aren't configuration, such as prompt templates, label maps, and fixed task lists. They are checked in. Docs may keep their images in `docs/assets/` instead. Configuration names each asset the code loads, by a path relative to the repository root. Generated files go to `outputs/`, and files from other projects to `third_party/`. Changing an asset the code loads changes results like a configuration change: record it in work memory.

**Keep runnable workflows in `examples/`.** `examples/` holds what a user runs to carry out a typical workflow: launch recipes, and shell scripts that run a whole training or evaluation by calling the entry points in `scripts/`. A recipe passes Hydra overrides and options to those entry points; it doesn't copy configuration defaults or reimplement an entry point. Nothing in `src/`, `scripts/`, or `tests/` imports or calls `examples/`. Examples are callers: update them with every interface change.

Create `third_party/`, `assets/`, and `examples/` only when something goes in them, at lite and at full.

## Style

- Format and lint with Ruff, using the repository's configuration or a 120-character line length. At lite, add Ruff only when the repository has no formatter or linter, and keep the one it uses, such as Black or Flake8.
- Bind unused unpacked positions to `_` and unused tails to `*_`.
- Use an assignment expression only when the value is consumed at once and the binding makes control flow clearer.
- Number the major stages of long workflow functions (`# 1. Load the task population`). In long modules or classes, mark only major groups, with a three-line divider at the group's indentation:

```python
# ------------------------------------------------------------------
# Checkpointing
# ------------------------------------------------------------------
```

## Docstrings and tests

**Document the contract, not the implementation.** Give public functions and classes, and complex private ones, a docstring: a short summary, then how a caller uses it. List parameters under `Args:` (constructor parameters in the class docstring), meaningful return values under `Returns:`, and exceptions a caller should handle under `Raises:`, covering accepted inputs, shapes, and observable behavior; a dict parameter lists the keys it reads, or becomes a model. Add `Notes:` only for caveats that affect usage and `Example:` only for a call that isn't obvious. Leave out algorithm steps, experiment measurements, and explanations of other components. When you change code, update the docstrings and comments that describe it.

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

**Start each entry point with its usage.** Every entry point in `scripts/` opens with a module docstring, or a header comment in a shell script, that says what it does and has a `Usage:` block with at least one complete command line with typical arguments. Other modules' docstrings state only the file's purpose.

```python
"""Evaluate a trained policy on a task split and write metrics to the run directory.

Usage:
    python scripts/evaluate.py model=qwen3-4b env=webshop eval.num_tasks=200
"""
```

**Test the contract, not the experiment settings.** Tests live in `tests/` and run with pytest. Keep each one small, fast, and hermetic: tiny fixtures, paths under `tmp_path`, process state changed only through `monkeypatch`, and no reads of the developer's `.env` or machine state, including through a command that loads `.env`. Each test calls production code: don't keep a helper or a patch point only so a test can reach it, and don't reimplement production logic in a test. Pass the few configuration values a test needs explicitly, and assert behavior, not the current values of checked-in experiment configs. At lite, this rule applies once the task writes tests or the repository has tests or uses pytest; add pytest and `tests/` if they are missing.

**Run what you changed.** Before calling a change done, run each changed entry point and stage past its first real step on a tiny input; `--help` runs none of it.

## Failures, logging, and performance

**Don't guard against your own code.** Trust the values your functions produce, the types their annotations promise, and the invariants their producers establish: access values directly and let the native exception propagate. Check only external input and drift: disagreement between components that meet through a file, a queue, or a process boundary and would otherwise run silently with wrong results, such as hashes of frozen inputs or identity checks across processes. Put identities of your own math in tests, not in runtime checks.

**Triage each check instead of converting it.** Decide for each `assert` or guard on its own: keep a check of external input or drift as a `raise` whose message names the value, since `assert` disappears under `python -O`, and delete the rest. A `require(condition, message)` helper is an `assert` by another name, and rewriting every `assert` as `if not ...: raise` keeps every guard the triage should remove.

**Let failures surface.** Catch an exception only to run a defined recovery or mandatory cleanup. Retries of failed requests to external services are explicit and counted. Never substitute another value for a missing or invalid required input or measurement.

**Log what informs a decision:** task performance, system behavior, and runtime, not bookkeeping that progress, configuration, or core metrics already give. Library code logs through loguru, or through a module-level `logging` logger when the repository doesn't have loguru; scripts may print results meant for the user.

**Record and save only what something reads.** Before adding a field to a result, receipt, metric, or schema, or saving an artifact such as a checkpoint, cache, or intermediate tensor, name the code that reads it, or the analysis, report, or resumed run that uses it; the run record that [records.md](records.md) lists needs no other reader. "Kept for review" names no reader, and a field with the same value on every write needs none. Don't write a field or artifact without a reader, and remove those whose last reader is gone.

**Keep optimizations that pay off on real workloads.** Keep batching or vectorization only when its measured gain on a realistic workload exceeds noise, and remove modes that don't. Time code with the repository's profiling decorators or context managers, adding one context manager if it has none, instead of scattered timers.
