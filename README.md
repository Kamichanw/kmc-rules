<h1 align="center">kmc-rules</h1>

<p align="center">
  <em>Kamichanw's Python codebase rules for coding agents.</em>
</p>

<p align="center">
  <img src="https://img.shields.io/github/stars/Kamichanw/kmc-rules?style=flat-square&color=111111&label=stars" alt="Stars">
  <img src="https://img.shields.io/badge/license-MIT-111111?style=flat-square" alt="MIT license">
</p>

<p align="center">
  <sub>English &middot; <a href="README.zh-CN.md">简体中文</a></sub>
</p>

---

kmc-rules is an Agent Skill that teaches coding agents how Kamichanw writes Python codebases: how entry points and configuration are structured, how interfaces change, how code is organized and tested, and where outputs and records are filed. The goal is code that stays direct, configurable, and traceable.

## What it changes

| Area | Instead of | kmc-rules asks for |
|---|---|---|
| Configuration and entry points | `cfg.get("lr", 1e-4)` masking missing required values, duplicated config defaults, or thick entry points | Thin entry points (Click for CLIs, Hydra + `configs/` for complex configured experiments; ordinary typed defaults otherwise), boundary validation, and direct reads of required values |
| Interfaces | Compatibility shims or readers kept for legacy code or artifacts | Callers updated and legacy paths deleted (single live contract; manually rewrite old artifacts to the current schema if new code must read them); deprecation or migration paths only for published APIs with external callers |
| Code organization | Gratuitous wrappers, trivial shared helpers, pointless locals, mixed-role monoliths, or overly fragmented modules and subpackages | Direct code (repeating a few simple lines inline over trivial helpers), cohesive role-based modules/subpackages, and leaf-only shared utilities |
| Style and docstrings | Unformatted code, unlabeled multi-stage functions, unexplained custom configs/designs, or docstrings that narrate the implementation | Ruff formatting/linting, numbered stage comments (`# 1. ...`) in long multi-stage functions, concise comments for custom configs and non-obvious designs, and docstrings for the caller-facing contract |
| Testing | Tests that assert checked-in defaults or skip running changed entry points | Fast, hermetic pytest tests of behavior and smoke runs of changed entry points |
| Failures | `try/except Exception` around working code; redundant checks on already-validated internal values | Catching only to recover or clean up, and checking external input, boundary drift, and silent-corruption invariants |
| Runs and outputs | Timestamped output directories or ad-hoc scratch mixed into persistent output paths | `outputs/{topic}/` named by task, experiment, or parameters for cross-session long-running work only (one-off outputs use a temp or requested path) |
| Records | Cross-session findings or breaking changes left only in chat | `docs/` (or `docs/wiki/`) for current docs, plus `docs/status.md` and `docs/work-memory/` strictly for cross-session long-running work |

## The rules

The rules an agent follows while it writes code are in [`skills/kmc-rules/SKILL.md`](skills/kmc-rules/SKILL.md) (with output and record rules in [`skills/kmc-rules/records.md`](skills/kmc-rules/records.md)). The rules and command for reorganizing existing code are in [`skills/kmc-refactor/SKILL.md`](skills/kmc-refactor/SKILL.md). Everything else in this repository packages the skills for different agents.

## Install

**Claude Code**, as two separate commands:

```text
/plugin marketplace add Kamichanw/kmc-rules
```

```text
/plugin install kmc-rules@kmc-rules
```

**Codex:**

```sh
codex plugin marketplace add Kamichanw/kmc-rules
codex plugin add kmc-rules@kmc-rules
```

**Any other agent:** install the skills with the [Skills CLI](https://www.skills.sh/docs/cli), and select `kmc-rules` and `kmc-refactor` when it asks:

```sh
npx skills add Kamichanw/kmc-rules
```

Step-by-step instructions for Copilot CLI, Gemini CLI, Qwen Code, Kimi Code, Devin CLI, Grok Build, Qoder, and manual installation are in [INSTALL.md](INSTALL.md).

## Usage

Start a new session after installing. Agents that support skills load kmc-rules when a task matches its description: implementing or changing Python code, or running experiments and recording their results. You can also ask for it by name:

> Use kmc-rules to add an evaluation script.

In Claude Code, `/kmc-rules:kmc-rules` loads it directly. In Claude Code and Codex, the plugin's [session hooks](#session-hooks) also turn the rules on in Python projects.

### Command

| Command | What it does |
|---|---|
| `/kmc-refactor [lite\|full] [path]` | Refactors existing code to the rules without changing behavior, verifying against a baseline (tests, smoke checks, or a tiny temporary run). Shows the structural plan before moving files. |

In Claude Code the full name is `/kmc-rules:kmc-refactor`; in Codex, `$kmc-rules:kmc-refactor`. Commit first so you have a clean base to diff against before running `/kmc-refactor`.

### Levels

kmc-rules has three levels. Name one when you load or switch it, as in `/kmc-rules:kmc-rules full` or "use kmc-rules full"; without one, it defaults to `lite`. The level holds for the rest of the session, `/kmc-refactor` included, and "kmc-rules off" turns the rules off. To set a repository's default level, add `kmc-rules level: full` to its `AGENTS.md` or `CLAUDE.md`.

| Level | While coding | With `/kmc-refactor` |
|---|---|---|
| `off` | No rules. | Defaults to `lite` unless a level argument is passed. |
| `lite` (default) | Every rule, within your current stack and layout: a rule that names a dependency or directory applies once the repository has it, and lite adds one only where the rule says so. | Removes redundancy, merges copied logic, and groups each directory by role. |
| `full` | Every rule as written: new code uses the named dependencies and directories where applicable, added if missing. | Also moves existing code onto the standard dependencies and layout where applicable. |

For outputs and records ([`records.md`](skills/kmc-rules/records.md)), current docs live in `docs/` (or `docs/wiki/`), while `docs/status.md`, `docs/work-memory/`, and `outputs/{topic}/` are strictly for cross-session long-running work (one-off single-session tasks skip status/work-memory entries and send ad-hoc outputs to a temp directory or requested path). Work-memory entries only require `Status` and concise findings (omit inapplicable fields), and `docs/status.md` links relevant weekly files as needed rather than mirroring every file mechanically.

### Session hooks

The Claude Code and Codex plugins run a small Python hook (`python3` on your `PATH`) at three points:

- **Session start:** in a Python project, or one whose `AGENTS.md` or `CLAUDE.md` sets a level, it announces the level and an index of the rules, and asks the agent to load the full skill before it writes code. After `/compact` or a resume, the session keeps its level.
- **Each prompt:** `/kmc-rules:kmc-rules [lite|full|off]`, or a standalone message such as "kmc-rules full" or "kmc-rules off", switches the level for the session. `/kmc-rules:kmc-rules` alone reports the current level.
- **Subagent start:** subagents learn the level and where the skill is.

Other clients load the skill when a task matches its description, or when you name it.

## Contributing

Issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first: changes to what a rule asks for start with an issue.

## License

[MIT](LICENSE) &middot; Copyright 2026 Kamichanw.
