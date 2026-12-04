<h1 align="center">kmc-rules</h1>

<p align="center">
  <em>Kamichanw's research codebase rules for coding agents.</em>
</p>

<p align="center">
  <img src="https://img.shields.io/github/stars/Kamichanw/kmc-rules?style=flat-square&color=111111&label=stars" alt="Stars">
  <img src="https://img.shields.io/badge/license-MIT-111111?style=flat-square" alt="MIT license">
</p>

<p align="center">
  <sub>English &middot; <a href="README.zh-CN.md">简体中文</a></sub>
</p>

---

kmc-rules is an Agent Skill that teaches coding agents how Kamichanw writes Python research code: how experiments are configured, how interfaces change, how code is organized and tested, and where run outputs and findings are filed. The goal is an experiment that stays configurable, an implementation that stays direct, and evidence that stays traceable.

## What it changes

| Area | Instead of | kmc-rules asks for |
|---|---|---|
| Configuration and entry points | `cfg.get("lr", 1e-4)` repeating a YAML default, and a `--lr` Click flag beside the Hydra override | Defaults only in `configs/`; values arrive through Hydra overrides and are read directly |
| Interfaces | An old signature kept as a compatibility shim | Every caller updated and the old path deleted |
| Code organization | Single-use helpers, locals, and wrapper classes | Inlined code, with helpers kept beside the code that owns them |
| Docstrings and tests | Docstrings that narrate the implementation; tests that assert the current experiment config | Docstrings for the caller-facing contract; small pytest tests of behavior |
| Failures | `try/except Exception` around working code; checks of values the code itself produced, rewritten from `assert` to `raise` or a `require()` helper | Catching only to recover or clean up, and keeping checks only for external input and drift between components |
| Runs and outputs | Timestamped output directories | `outputs/{topic}/`, with names taken from the experiment and its parameters |
| Research records | Findings left only in the chat | A dated entry in the week's `docs/work-memory/` file, with ongoing work in `docs/research-status.md` |

## The rules

The rules an agent follows while it writes code are in [`skills/kmc-rules/SKILL.md`](skills/kmc-rules/SKILL.md). The rules that apply only when reorganizing existing code are in [`skills/kmc-refactor/SKILL.md`](skills/kmc-refactor/SKILL.md). The other skills are commands, and everything else in this repository packages the skills for different agents.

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

**Any other agent:** install the skills with the [Skills CLI](https://www.skills.sh/docs/cli), and select `kmc-rules` and the three commands when it asks:

```sh
npx skills add Kamichanw/kmc-rules
```

Step-by-step instructions for Copilot CLI, Gemini CLI, Qwen Code, Kimi Code, Devin CLI, Grok Build, Qoder, and manual installation are in [INSTALL.md](INSTALL.md).

## Usage

Start a new session after installing. Agents that support skills load kmc-rules when a task matches its description: implementing or changing research code, or running experiments and recording their results. You can also ask for it by name:

> Use kmc-rules to add an evaluation script.

In Claude Code, `/kmc-rules:kmc-rules` loads it directly. In Claude Code and Codex, the plugin's [session hooks](#session-hooks) also turn the rules on in Python projects.

### Commands

| Command | What it does |
|---|---|
| `/kmc-review` | Reviews the current diff against the rules: only the changed lines, plus the callers and references the change left stale. Lists numbered findings with the rule and the fix, and changes no code. Name a target to change what it reviews: `staged`, a commit range, a branch, or a pull request. |
| `/kmc-refactor [lite\|full] [path]` | Refactors existing code to the rules at the current level, and checks that a baseline run's outputs don't change. It shows the module plan before moving files. |
| `/kmc-gain [base]` | Shows the impact scoreboard: counts of rule signals in your production code, such as copied code, fallback reads, asserts and assert-like guards, and undocumented or untyped public API, now and at a base commit. Read-only. |

In Claude Code the full names are `/kmc-rules:kmc-review`, `/kmc-rules:kmc-refactor`, and `/kmc-rules:kmc-gain`; in Codex, `$kmc-rules:kmc-review` and so on. A typical refactor: commit, run `/kmc-refactor`, then `/kmc-review` on the result and `/kmc-gain` to compare it with the commit.

### Levels

kmc-rules has three levels. Name one when you load it, as in `/kmc-rules:kmc-rules full` or "use kmc-rules full"; without one, it uses `lite`. The level holds for the rest of the session, commands included, and "kmc-rules off" turns the rules off. To change a repository's default, add a line such as `kmc-rules level: full` to its `AGENTS.md` or `CLAUDE.md`.

| Level | While coding | With `/kmc-refactor` |
|---|---|---|
| `off` | No rules. | No rules. |
| `lite` (default) | Every rule, within your current stack and layout: a rule that names a dependency or directory applies once the repository has it, and lite adds one only where the rule says so. Research records go in `docs/` and run outputs in `outputs/`. | Removes redundancy, merges copied logic, and groups each directory by purpose. |
| `full` | Every rule as written: new code uses the dependencies and directories the rules name, added if missing. | Also moves existing code onto that stack and layout. |

### Session hooks

The Claude Code and Codex plugins run a small Python hook (`python3` on your `PATH`) at three points:

- **Session start:** in a Python project, or one whose `AGENTS.md` or `CLAUDE.md` sets a level, it announces the level and an index of the rules, and asks the agent to load the full skill before it writes code. After `/compact` or a resume, the session keeps the level it had.
- **Each prompt:** `/kmc-rules:kmc-rules <level>`, or a message that is only "kmc-rules full" or "kmc-rules off", switches the level for the session. `/kmc-rules:kmc-rules` alone reports the current level.
- **Subagent start:** subagents learn the level and where the skill is.

Other clients load the skill when a task matches its description, or when you name it.

## Contributing

Issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first: changes to what a rule asks for start with an issue.

## License

[MIT](LICENSE) &middot; Copyright 2026 Kamichanw.
