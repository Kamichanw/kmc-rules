# Install kmc-rules

Choose the installation method for your client. Each route installs the same
[skills](skills/): the `kmc-rules` rules and the `kmc-review`, `kmc-refactor`, and
`kmc-gain` commands. The Claude Code and Codex plugins also add the
[session hooks](README.md#session-hooks), which need `python3` on your `PATH`.

## Claude Code

Run these as two separate commands in Claude Code:

```text
/plugin marketplace add Kamichanw/kmc-rules
/plugin install kmc-rules@kmc-rules
```

Start a new session. In a Python project the hooks announce the kmc-rules level;
invoke `/kmc-rules:kmc-rules` to switch it, or a command such as `/kmc-rules:kmc-review`.

## Codex

```sh
codex plugin marketplace add Kamichanw/kmc-rules
codex plugin add kmc-rules@kmc-rules
```

If Codex asks you to trust the plugin's lifecycle hooks, review and trust them in
`/hooks`. Start a new session, confirm the plugin is installed, and select its skill.
In the desktop app, look for `kmc-rules` in the Plugins Directory. A standalone
installation can be invoked as `$kmc-rules`.

## GitHub Copilot CLI

```sh
copilot plugin marketplace add Kamichanw/kmc-rules
copilot plugin install kmc-rules@kmc-rules
```

In an interactive Copilot CLI session, the equivalents are
`/plugin marketplace add Kamichanw/kmc-rules` and
`/plugin install kmc-rules@kmc-rules`.

## Qoder

Install from a local checkout in a Qoder CLI version with plugin support:

```sh
qoder plugins install /absolute/path/to/kmc-rules
```

Then open a new session and select the bundled skill.

## Gemini CLI and Qwen Code

Both routes use the same extension, with its bundled skills and the
`/kmc-review`, `/kmc-refactor`, and `/kmc-gain` commands from
[`commands/`](commands/):

```sh
# Gemini CLI
gemini extensions install https://github.com/Kamichanw/kmc-rules

# Qwen Code
qwen extensions install Kamichanw/kmc-rules:kmc-rules
```

## Kimi Code

From a Kimi Code session:

```text
/plugins install https://github.com/Kamichanw/kmc-rules
```

Reload or start a new session, then select the plugin skill.

## Devin CLI

```sh
devin plugins install Kamichanw/kmc-rules
```

## Grok Build

Review the source before approving plugin trust. Install the plugin, then enable
`kmc-rules` from `/plugins` if it is not already enabled:

```sh
grok plugin install Kamichanw/kmc-rules --trust
```

## Standalone skills

For a local installation, copy the [`skills/kmc-rules/`](skills/kmc-rules/),
[`skills/kmc-review/`](skills/kmc-review/), [`skills/kmc-refactor/`](skills/kmc-refactor/),
and [`skills/kmc-gain/`](skills/kmc-gain/) folders side by side into your client's
skill directory, keeping their names: the commands read `../kmc-rules/SKILL.md` and
run `../kmc-rules/scripts/kmc_scan.py`. Standalone copies don't include the session hooks.
Examples of project-scoped destinations for `kmc-rules`:

| Client | Destination in your research repository |
|---|---|
| Codex | `.agents/skills/kmc-rules/` |
| Claude Code | `.claude/skills/kmc-rules/` |
| OpenCode | `.opencode/skills/kmc-rules/` |

Use the [Skills CLI](https://www.skills.sh/docs/cli) to install the same skills
for a selected client and scope, selecting `kmc-rules` and the three commands
when it asks:

```sh
npx skills add Kamichanw/kmc-rules
```

Reload the client or start a new session, then ask it to use `kmc-rules`.

## Updates and removal

Use the same client or skill manager that installed it. For example, to refresh
the Codex marketplace, run `codex plugin marketplace upgrade kmc-rules`.
For a manual copy, replace or remove only the copied `kmc-rules` folder.
