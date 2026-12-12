# Runs, outputs, and records

Part of [SKILL.md](SKILL.md). Applies at `lite` and `full`.

## Documentation hygiene

| Location | Holds |
|---|---|
| `AGENTS.md` (or `CLAUDE.md`) | Durable rules for working in the repository |
| `docs/` or `docs/wiki/` | Current architecture, interfaces, configuration, schemas, and usage |
| `docs/status.md` | Ongoing cross-session work and links to relevant weekly records |
| `docs/work-memory/` | Dated findings and decisions for cross-session work |

- Explain concepts in prose and link to source or config files with repository-relative links instead of copying field tables or defaults.
- Refer to git-ignored paths (such as `outputs/`) in inline code rather than Markdown links so links stay valid on a fresh clone.
- Never commit secrets, credentials, internal hostnames/IPs, or machine-specific paths in docs.

## Work memory and status

Use `docs/work-memory/` and `docs/status.md` only for cross-session long-running work—multi-session investigations, experiments, or ongoing tasks whose findings and state must persist across sessions (skip them for one-off or single-session tasks such as temporary baselines or scratch checks).

**Keep one work-memory file per week.** Name it `docs/work-memory/YYYY-MM-DD.md` after the week's Monday (no `docs/work-memory/README.md`) and append Monday–Sunday entries oldest first. Cover ongoing investigation/experiment findings and breaking changes (contracts, configs, env vars, outputs, or external dependencies) from that work.

- Status labels: `settled`, `provisional`, `rejected`, `retracted`, or `superseded`. Cap conclusions at `provisional` until the real execution path is verified.
- Append corrections on the date found (linking the original entry) and mark the earlier conclusion `superseded` or `retracted` without rewriting history.

```markdown
### YYYY-MM-DD — Topic or change

**Status:** provisional. Finding, scope or conditions measured under, and remaining uncertainty.
**Question:** what was asked or changed.
**Lesson:** what later work should keep or avoid.
**Verification:** checks actually run, including any blocked.
**Artifacts:** report/doc links and paths to git-ignored outputs.
```

Only `**Status:**` (with an English status keyword) and concise findings are required; include whichever of the other fields apply and omit the rest (field labels may be English or Chinese).

**Keep `docs/status.md` current.** Track ongoing cross-session work in this single file.

- Each ongoing item states its desired outcome, latest dated evidence, open next step or blocker, and links to its records—clearly separating planned work from verified running jobs.
- Record a finished item's outcome in work memory before removing it.
- Link relevant weekly work-memory files with brief topic summaries for navigation (no need to mirror every weekly file mechanically).

## Runs and outputs

Keep runtime state and logs out of checked-in paths; create `outputs/` when needed for cross-session work.

**Write run and analysis outputs to `outputs/{topic}/`.** Use `outputs/{topic}/` only for cross-session long-running work (drafts, analysis, and run artifacts reused across sessions); send one-off or single-session outputs to a temp directory or the requested path.

**Name outputs by what they contain.** Identify files and directories by task, experiment, or parameters so parallel runs don't collide—avoid bare timestamp, session, or turn directory names (override Hydra's default timestamped `hydra.run.dir` when using Hydra). Never silently overwrite a completed run directory; replace it only intentionally or use a distinct identifier.

**Record every run inside its run directory.** Entry points that create a run directory write the launch command, composed configuration, and run log there. Save only artifacts and result fields that have an actual consumer.
