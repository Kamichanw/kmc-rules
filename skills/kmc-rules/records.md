# Runs, outputs, and research records

Part of the kmc-rules skill ([SKILL.md](SKILL.md)). These rules apply as written at lite and full alike: create the directories they name when missing.

## Runs and outputs

**Write research outputs to `outputs/{topic}/`.** Drafts, scratch analysis, and run artifacts for a topic all go there, reused across turns and sessions. One-off requests unrelated to research go to the requested path or a temp directory, not `outputs/` or `docs/work-memory/`.

**Name outputs by what they contain.** Distinguish files and directories by task, experiment, or parameter identifiers so parallel runs don't collide—no session, turn, or timestamp directories. Overwrite an existing run directory only to replace a failed run, and don't relocate artifacts after a failure or during cleanup.

**Record every run inside its run directory.** Entry points that create a run directory write the launch command and composed configuration into it and send their log there (alongside protocol, reports, snapshots, and runtime state such as nodes or GPUs).

## Research records

**File each kind of information in one place.**

| Location | Holds |
|---|---|
| `AGENTS.md` (or client equivalent, e.g., `CLAUDE.md`) | Durable rules for working in the repository |
| `docs/README.md` | Map of the docs and how to maintain them |
| `docs/research-status.md` | Ongoing work and the weekly-memory index |
| `docs/wiki/` | How things currently work: architecture, interfaces, configuration, schemas, usage |
| `docs/work-memory/` | Dated measurements, findings, and decisions |
| Run directories under `outputs/{topic}/` | Protocols, commands, composed config, logs, reports, snapshots, runtime state |

Link to the owning page, source file, or config file with a repository-relative Markdown link instead of copying defaults, schemas, or field lists.

**Keep one work-memory file per week.** Name it `docs/work-memory/YYYY-MM-DD.md` after the Monday starting the week, and add all Monday–Sunday entries there—covering experiment findings as well as renamed outputs, schema IDs, or environment variables, dropped overrides, and asset or `third_party/` updates.

- Order entries oldest first; include the timezone on any timestamp.
- Status labels: `settled`, `provisional`, `rejected`, `retracted`, or `superseded`. Without running the real execution path (not just synthetic or CPU checks), cap conclusions at `provisional`, and a finished run alone is not evidence for a scientific claim.
- Append corrections on the date found—including bugs discovered later in code an entry reported as verified—linking the entry corrected, and mark the old conclusion `superseded` or `retracted` without rewriting its history.

```markdown
### YYYY-MM-DD — Experiment or change

**Status:** provisional. The finding, the budget it was measured under, and what remains uncertain.
**Question:** what was asked or changed.
**Lesson:** what later work should keep or avoid.
**Verification:** the checks actually run, including any that were blocked.
**Artifacts:** repository-relative links to reports, results, and logs.
```

Keep every field of the template (translated if the docs use another language) and write `"none"` instead of dropping one.

**Keep `docs/research-status.md` current.** It has only two sections: ongoing work and the weekly-memory index.

- Each ongoing item states its objective (the desired outcome, not completed steps), latest dated evidence, next step or blocker (carry an old next step forward only when evidence shows it is still open), and links to its records.
- Distinguish planned work from running jobs, and mark potentially stale runtime claims as unverified.
- Record a finished item's outcome in work memory before removing it.
- List each weekly file once, oldest first, with a one-line topic summary. Don't add other dashboards, topic handoff files, or a work-memory README.
