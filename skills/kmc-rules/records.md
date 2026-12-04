# Runs, outputs, and research records

Part of the kmc-rules skill ([SKILL.md](SKILL.md)). These rules apply as written at lite and full alike: create the directories they name when the repository lacks them.

## Runs and outputs

**Write research outputs to `outputs/{topic}/`.** Drafts, scratch analysis, and run artifacts for a research topic all go there, and later turns and sessions reuse the same directory. Output from one-off requests unrelated to the research goes to the requested destination or a temporary location, not into `outputs/` or `docs/work-memory/`.

**Name outputs by what they contain.** Distinguish files and directories by task, experiment, or parameter identifiers so different settings and parallel runs don't collide; don't add session, turn, or timestamp directories. A rerun with the same settings writes to the same place only to replace a run that failed. Keep temporary diagnostics apart from durable results, and keep each log next to the results or summary it belongs to. Don't relocate artifacts because a run failed or during cleanup.

**Each run directory holds the run's operational record:** its protocol, launch command, composed configuration, raw logs, detailed reports, snapshots, and runtime state such as the nodes or GPUs it occupies. Entry points that create a run directory write the command line and the composed configuration into it and send their log there.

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
- Label each conclusion `settled`, `provisional`, `rejected`, `retracted`, or `superseded`. A conclusion whose real execution path wasn't run, such as a change checked only on synthetic or CPU inputs, is at most `provisional`, and a run that finished is not by itself evidence for a scientific claim.
- Write one account per event, and link to it from related entries instead of repeating it.
- Record a correction on the date it is found and link the entry it corrects; a bug found in code that an entry reported as verified is a correction too. Mark that entry's conclusion superseded or retracted without rewriting its history.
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

Keep every field of the template, translated when the docs use another language, and write "none" instead of dropping one. When you add to a weekly file, check its other entries against these rules too: add the fields they dropped, and correct an overstated label with a correction entry.

**Keep `docs/research-status.md` current.** It has only two sections: ongoing work and the weekly-memory index.

- Each ongoing item states its objective, as the result it is after rather than a step already taken, its latest dated evidence, its next step or blocker, and links to its records.
- Distinguish what is planned from what is running, and mark runtime claims that may be stale as unverified.
- Carry an old next step forward only when evidence shows it is still open.
- Record a finished item's outcome in work memory before removing it.
- List each weekly file once, oldest first, with a one-line topic summary. Don't add other dashboards, topic handoff files, or a work-memory README.
