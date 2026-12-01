# Install kmc-rules

Choose the installation method for your client. Each route installs the same
[skill](skills/kmc-rules/) without adding always-on project rules.

## Claude Code

Run these as two separate commands in Claude Code:

```text
/plugin marketplace add Kamichanw/kmc-rules
/plugin install kmc-rules@kmc-rules
```

Start a new session and invoke `/kmc-rules:kmc-rules`.

## Codex

```sh
codex plugin marketplace add Kamichanw/kmc-rules
codex plugin add kmc-rules@kmc-rules
```

Start a new session, confirm the plugin is installed, and select its skill. In the
desktop app, look for `kmc-rules` in the Plugins Directory. A standalone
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

Both routes use the same extension and its bundled skill:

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

## Standalone skill

For a local installation, copy the entire [`skills/kmc-rules/`](skills/kmc-rules/)
folder to your client's skill directory, keeping the folder name `kmc-rules`.
Examples of project-scoped destinations:

| Client | Destination in your research repository |
|---|---|
| Codex | `.agents/skills/kmc-rules/` |
| Claude Code | `.claude/skills/kmc-rules/` |
| OpenCode | `.opencode/skills/kmc-rules/` |

Use the [Skills CLI](https://www.skills.sh/docs/cli) to install the same skill
for a selected client and scope:

```sh
npx skills add Kamichanw/kmc-rules --skill kmc-rules
```

Reload the client or start a new session, then ask it to use `kmc-rules`.

## Updates and removal

Use the same client or skill manager that installed it. For example, to refresh
the Codex marketplace, run `codex plugin marketplace upgrade kmc-rules`.
For a manual copy, replace or remove only the copied `kmc-rules` folder.
