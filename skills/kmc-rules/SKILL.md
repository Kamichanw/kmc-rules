---
name: kmc-rules
description: >-
  Kamichanw's rules for Python research codebases: Hydra configuration behind Click entry
  points, Pydantic validation, interface changes, code layout, docstrings and pytest tests,
  experiment outputs under outputs/, and dated records in docs/work-memory/. Use when
  implementing, refactoring, or reviewing research code, or when running experiments and
  recording their results.
license: MIT
metadata:
  repository: https://github.com/Kamichanw/kmc-rules
  version: "0.1.0"
---

# Kamichanw's Research Codebase Rules

Keep the experiment configurable, the implementation direct, and the evidence traceable.

Apply these rules to the code and records the task touches, and leave the rest of the repository as it is. Start where the task changes something:

- **Training or evaluation entry point:** trace configuration → CLI → implementation (*Configuration and entry points*).
- **Refactor or interface change:** start at the contract and its consumers (*Interfaces and refactors*).
- **Run, analysis, or handoff:** start at the artifacts and evidence (*Runs and outputs*, *Research records*).

The rules on code organization, style, docstrings, and tests apply to any code you write.

## Configuration and entry points

**Experiment settings live in `configs/`.** Give every experiment-tunable value its default in the checked-in configuration, and don't repeat it in Python fields, parameters, or fallbacks. Read required fields directly so a missing one fails where it is read: no `get`, `getattr`, `or`, or conditional defaults. Functions and classes that serve developers or other components, rather than experiments, follow ordinary API design and may take defaults. Name the raw `DictConfig` `cfg` and validated configuration objects `config`, or `*_config` when several are in scope, without a leading underscore.

**Each layer does one job.** Entry points live in `scripts/` and use Click; implementation lives in `src/`, and scripts only wire it together. Click defines commands and the options that are not configuration; Hydra composes the configuration and applies overrides. Give each configuration value one way in, the Hydra override, rather than also exposing it as a Click option. Build objects whose class is chosen in configuration, including the Pydantic configuration models, with `hydra.utils.instantiate` on their `_target_`.

**Keep environment variables in `.env`.** Credentials, service endpoints, and machine-specific paths go in a git-ignored `.env` at the repository root, which entry points load with `load_dotenv` before anything reads them. Check in a `.env.example` that lists each variable and what uses it. Configuration that needs one of these values reads it with `${oc.env:NAME}` instead of hard-coding it in YAML.

**Validate once at the boundary, then trust the values.** Validate configuration with Pydantic as it enters the program, and external data such as serialized files and API responses where it is read. Express ranges and closed sets in the model with `Field` constraints, `Literal` types, or validators rather than separate checks. Past that boundary, don't re-check, defensively cast, or fall back on validated values. Convert types only at untyped boundaries (environment variables, serialized input, third-party responses) or where an API needs another representation.

**Choose the simplest data shape that carries the contract.**

- Primitive settings: plain Python types. Don't wrap them in one-off models or named `Annotated` aliases just to run validation.
- Values you only collect, replay, or render: plain lists and dicts.
- Short-lived groups of values whose field names carry no invariant: separate values or a tuple.
- Data that needs validation, serialization, derived behavior, or its own type in annotations: a Pydantic model.
- Trusted internal state, such as coupled mutable state or resource leases: a plain dataclass.
- A few arguments passed straight to one third-party constructor: a `*_kwargs` mapping. Switch to a typed config model once the group needs validation or derived behavior, has several consumers, or has enough structure that a mapping would hide it.

## Interfaces and refactors

**Keep one live version of each contract.** When you replace an interface, update every caller and remove the old signature, CLI form, alias, schema reader, migration, wrapper, or shim instead of keeping backward compatibility. When a one-to-many relation becomes exactly one, switch to the element type and remove the loops, aggregate counters, and variability tests along the producer–consumer path. Remove fields and options whose value never changes, and production code that only tests use. Confine redundancy cleanup to production code; change tests and analysis scripts only where a contract they depend on changed.

**Name things for what they do.** Use precise domain or upstream terms instead of catch-alls such as `process`, `handle`, or `extract`, or project-specific abbreviations. Name a member for the role it plays for its owner, not for one implementation. Components that play the same role get the same structure: align their ownership, lifecycle, method names, argument meaning, return shape, and error behavior. Where behavior, cardinality, lifecycle, or ownership really differs, make the difference visible in the name or interface instead of forcing a shared abstraction.

**Order parameters by role:** primary inputs, then required dependencies, then options.

- Inputs that define what the call works on (primary data, dependencies, and structural inputs such as sizes) are positional-or-keyword, and callers pass them positionally unless a name prevents a real ambiguity.
- Execution options such as seeds, flags, and limits are keyword-only, even when required. Classify by role; being required or having a default doesn't decide it.
- Keep upstream signatures as they are, including callback parameters you don't use. Use positional-only or variadic parameters only when the contract needs them, and don't add placeholder defaults or wrappers to make an ordering legal.

## Code organization

**Reuse before adding.** Use the repository's existing setup and teardown mechanisms, such as context managers and framework hooks, instead of building parallel ones. Extract a new abstraction only once a second real use shows the shared contract.

**Inline single-use code by default.**

- Inline a local variable used once, unless it names a distinct phase or invariant, keeps the expression from becoming complex or overrunning the line limit, avoids recomputation, or pins a value that could change between reads.
- Inline a short private helper with one production caller. Keep it if it is a callback, hook, context manager, decorator, or a substantial independent algorithm.
- Nest a helper inside its only consuming function when it is a callback or closure, is recursive, or is called from several places in that function. Let it capture the enclosing state and drop the leading underscore. Inline a nested helper that is called once.
- Keep a helper with a single consuming function at module scope only when it is a substantial algorithm, a decorator whose identity must persist across calls, a context manager, or a framework or subclass hook.

**Keep class-specific helpers on the class.**

- A cheap, side-effect-free value derived from instance state is a property. Expensive or state-changing computations stay methods.
- A helper that needs no instance state but belongs to the class is a static or class method, called through `self`.
- Independent algorithms, computations that combine several peer objects, and parsers that run before the object exists go at module scope with a leading underscore.
- When a computation only needs a raw field, use the field instead of building a rich object to reach its property.

**Mark visibility by production use.** Prefix class-internal members and subclass-only extension points with an underscore, even when tests access them. A member is external when another class, module function, or file reads it. Dataclass and Pydantic fields are the type's public shape and stay unprefixed.

**Lay out code in reading order.** In a class: fields, construction, identity and state properties, then workflows in lifecycle order through cleanup. Within each group, entry points come before hooks and implementations, callers before callees, and shared helpers last. Keep paired operations, getters and setters, and overloads together. Order the methods of parallel components the same way by role, not by name or visibility.

**Import at module scope.** Import locally only for initialization order, backend selection, an unavoidable cycle, or measured startup cost. Put annotation-only imports under `TYPE_CHECKING`; types used at runtime, including Pydantic field types, need normal imports.

## Style

- Format and lint with the repository's Ruff configuration. If it has none, use a 120-character line length.
- Bind unused unpacked positions to `_` and unused tails to `*_`.
- Use an assignment expression only when the value is consumed immediately and the binding makes ownership or control flow clearer.
- Keep module docstrings to the file's purpose.
- Mark the major stages of long workflow functions with numbered comments (`# 1. Load the task population`).
- In long modules or classes, mark only major groups with a three-line divider at the group's indentation:

```python
# ------------------------------------------------------------------
# Checkpointing
# ------------------------------------------------------------------
```

## Docstrings and tests

**Document the contract, not the implementation.** Write docstrings for public functions and classes and for complex private ones, in the style of Hugging Face TRL: a short summary of what it does, then how a caller uses it. List relevant parameters under `Args:`, including constructor parameters in the class docstring, and meaningful return values under `Returns:`, covering accepted inputs, shapes, and observable behavior. Add `Notes:` only for caveats that affect usage, and `Example:` only when a call or transformation is not obvious. Leave out private helpers, algorithm steps, experiment measurements, and explanations of other components unless the behavior is part of the contract.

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

**Test the contract, not the experiment settings.** Put tests in `tests/` and run them with pytest. Keep each test small and fast: tiny inputs or fixtures, exercising only the behavior under test. Pass the few configuration values a test needs explicitly, and assert behavior rather than the current values of checked-in experiment configs. When the change is to config composition, overrides, or validation, test that behavior without pinning tunable defaults.

## Failures, logging, and performance

**Don't guard against your own code.** Skip checks for what the repository already guarantees: values your own functions produce, types their annotations promise, and invariants their producers establish. Access the value directly and let the native exception, such as `KeyError` or `AttributeError`, propagate. Check only external input and drift between components that would otherwise run silently with wrong results.

**Let failures surface.** Catch an exception only to run a defined recovery or mandatory cleanup; otherwise let the original traceback propagate. Retries of failed requests to external services, such as model APIs, are explicit and counted. Never substitute another value for a missing or invalid required input or measurement.

**Log what informs a decision.** Console and dashboard output covers task performance, system behavior, and runtime. Leave out bookkeeping that can be derived from progress, configuration, or core metrics, and write lower-priority diagnostics to local files.

**Keep optimizations that pay off on real workloads.** Keep batching or vectorization only when its measured gain on a realistic workload exceeds noise, and remove modes that don't. Time code with the existing profiling decorators or context managers, not scattered timers.

## Runs and outputs

**Write research outputs to `outputs/{topic}/`.** Drafts, scratch analysis, and run artifacts for a research topic all go there, and later turns and sessions reuse the same directory. Output from one-off requests unrelated to the research goes to the requested destination or a temporary location, not into `outputs/` or `docs/work-memory/`.

**Name outputs by what they contain.** Distinguish files and directories by task, experiment, or parameter identifiers so different settings and parallel runs don't collide; don't add session, turn, or timestamp directories. A rerun with the same settings writes to the same place only to replace a run that failed. Keep temporary diagnostics apart from durable results, and keep each log next to the results or summary it belongs to. Don't relocate artifacts because a run failed or during cleanup.

**Each run directory holds the run's operational record:** its protocol, launch command, raw logs, detailed reports, snapshots, and runtime state such as the nodes or GPUs it occupies.

## Research records

**File each kind of information in one place.**

| Location | Holds |
|---|---|
| `AGENTS.md` (or the client's equivalent, such as `CLAUDE.md`) | Durable rules for working in the repository |
| `docs/README.md` | Map of the docs and how to maintain them |
| `docs/research-status.md` | Ongoing work and the weekly-memory index |
| `docs/wiki/` | How things currently work: architecture, interfaces, configuration, schemas, usage |
| `docs/work-memory/` | Dated measurements, findings, and decisions |
| Run directories under `outputs/{topic}/` | Protocols, commands, logs, reports, snapshots, runtime state |

Link to the owning page, source file, or config file with a repository-relative Markdown link instead of copying defaults, schemas, or field lists.

**Keep one work-memory file per week.** Name it `docs/work-memory/YYYY-MM-DD.md` after the Monday that starts the week, and add every entry from Monday through Sunday to it.

- Order entries oldest first, keeping the recorded order within a day when there are no timestamps. State the timezone of any timestamp.
- Start each entry with its finding or outcome, then record the event date, the question or change, the reusable lesson, the limits of the evidence, the verification actually performed, and the artifact paths.
- Label each conclusion `settled`, `provisional`, `rejected`, `retracted`, or `superseded`.
- Write one account per event, and link to it from related entries instead of repeating it.
- Record a correction on the date it is found and link the entry it corrects. Mark that entry's conclusion superseded or retracted without rewriting its history.
- Date backfilled entries by the event when there is evidence for it; otherwise use the filing date and state its basis. Keep notes about missing paths and uncertainty.
- End the file with an artifact index linking detailed reports, tables, and logs.

```markdown
### YYYY-MM-DD — Experiment or change

**Status:** provisional. The finding, the budget it was measured under, and what remains uncertain.
**Question:** what was asked or changed.
**Lesson:** what later work should keep or avoid.
**Verification:** the checks actually run, including any that were blocked.
**Artifacts:** repository-relative links to reports, results, and logs.
```

**Keep `docs/research-status.md` current.** It has only two sections: ongoing work and the weekly-memory index.

- Each ongoing item states its objective, latest dated evidence, next step or blocker, and links to its records.
- Distinguish what is planned from what is running, and mark runtime claims that may be stale as unverified.
- Carry an old next step forward only when evidence shows it is still open.
- Record a finished item's outcome in work memory before removing it.
- List each weekly file once, oldest first, with a one-line topic summary. Don't add other dashboards, topic handoff files, or a work-memory README.
