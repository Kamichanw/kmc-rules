# Contributing

Thanks for helping. Issues and pull requests are both welcome; this page says where to start and what a pull request needs.

## Rule changes start with an issue

[`skills/kmc-rules/SKILL.md`](skills/kmc-rules/SKILL.md) and the refactoring rules in [`skills/kmc-refactor/SKILL.md`](skills/kmc-refactor/SKILL.md) record Kamichanw's own conventions, so a change to what a rule asks for needs agreement first. Open an issue that shows:

- what the agent did, and in what kind of task
- which rule was missing, wrong, or misread
- the wording you propose

A pull request that makes an existing rule clearer or more accurate without changing what it asks for can skip the issue.

## How rules are written

- State what to do. Add a prohibition only for a specific mistake it prevents, and leave out disclaimers and hedges such as "where applicable".
- Use one term per concept. Define a term the first time it appears if a reader could misread it.
- Show a short example, such as a file name or a code shape, when it is easier to follow than a description.
- Put each rule in the section for its topic, and state it once. A rule for code being written goes in `kmc-rules`, and one for runs, outputs, or research records in its `records.md`; a rule that applies only when reorganizing existing code goes in `kmc-refactor`.
- Mark a rule that applies only at some levels in its heading, such as `(full)`. A rule that lite should apply, or add a dependency for, even when the repository lacks what it names says so in its own text, with the condition. Don't list rules in *Levels*.
- Start each rule in `kmc-rules/SKILL.md` with its name in bold, as in `**Reuse before adding.**`: the session hook builds its rule index from these names, and the scanner in `kmc-rules/scripts/kmc_scan.py` labels each signal with the rule it measures. When you rename a rule, update its label there.

## Packaging and documentation

Fixes to installation steps, plugin manifests, and docs don't need an issue first. Test the install route you changed on its client, and name the client and version in the pull request.

`README.md` and `README.zh-CN.md` carry the same content. Update both in the same pull request, or say which one still needs the change.

## Releases

The maintainer bumps the version at release time. It appears in `skills/kmc-rules/SKILL.md`, `gemini-extension.json`, and the `plugin.json` files under `.claude-plugin/`, `.codex-plugin/`, `.devin-plugin/`, `.github/plugin/`, and `.qoder-plugin/`; keep them equal.

## Pull requests

Keep each pull request to one change, and link the issue it addresses.
