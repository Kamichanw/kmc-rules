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
| Interfaces and refactors | An old signature kept as a compatibility shim | Every caller updated and the old path deleted |
| Code organization | Single-use helpers, locals, and wrapper classes | Inlined code, with helpers kept beside the code that owns them |
| Docstrings and tests | Docstrings that narrate the implementation; tests that assert the current experiment config | Docstrings for the caller-facing contract; small pytest tests of behavior |
| Failures | `try/except Exception` around working code; re-checks of values the code itself produced | Catching only to recover or clean up, and letting the traceback through |
| Runs and outputs | Timestamped output directories | `outputs/{topic}/`, with names taken from the experiment and its parameters |
| Research records | Findings left only in the chat | A dated entry in the week's `docs/work-memory/` file, with ongoing work in `docs/research-status.md` |

## The rules

kmc-rules is one file: [`skills/kmc-rules/SKILL.md`](skills/kmc-rules/SKILL.md). Everything else in this repository packages that file for different agents.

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

**Any other agent:** install the skill with the [Skills CLI](https://www.skills.sh/docs/cli):

```sh
npx skills add Kamichanw/kmc-rules --skill kmc-rules
```

Step-by-step instructions for Copilot CLI, Gemini CLI, Qwen Code, Kimi Code, Devin CLI, Grok Build, Qoder, and manual installation are in [INSTALL.md](INSTALL.md).

## Usage

Start a new session after installing. Agents that support skills load kmc-rules when a task matches its description: implementing, refactoring, or reviewing research code, or running experiments and recording their results. You can also ask for it by name:

> Use kmc-rules to refactor current codebase.

In Claude Code, `/kmc-rules:kmc-rules` loads it directly. kmc-rules installs only the skill, with no always-on rules or hooks.

## Contributing

Issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first: changes to what a rule asks for start with an issue.

## License

[MIT](LICENSE) &middot; Copyright 2026 Kamichanw.
