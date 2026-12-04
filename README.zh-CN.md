<h1 align="center">kmc-rules</h1>

<p align="center">
  <em>Kamichanw 写给 coding agent 的研究代码规范。</em>
</p>

<p align="center">
  <img src="https://img.shields.io/github/stars/Kamichanw/kmc-rules?style=flat-square&color=111111&label=stars" alt="Stars">
  <img src="https://img.shields.io/badge/license-MIT-111111?style=flat-square" alt="MIT license">
</p>

<p align="center">
  <sub><a href="README.md">English</a> &middot; 简体中文</sub><br>
  <sub>本文译自英文 README，如有出入，以<a href="README.md">英文版</a>为准。</sub>
</p>

---

kmc-rules 是一个 Agent Skill，把 Kamichanw 写 Python 研究代码的约定教给 coding agent：实验怎么配置、接口怎么修改、代码怎么组织和测试、运行产物和结论放在哪里。目标是让实验保持可配置、实现保持直接、证据可以追溯。

## 它会改变什么

| 方面 | 不再这样做 | kmc-rules 的要求 |
|---|---|---|
| 配置与入口 | 用 `cfg.get("lr", 1e-4)` 在 Python 里重复 YAML 默认值，并在 Hydra override 之外再加一个 `--lr` Click 参数 | 默认值只放在 `configs/`；配置值只通过 Hydra override 传入，代码里直接读取 |
| 接口 | 保留旧签名作为兼容层 | 更新所有调用方，删掉旧路径 |
| 代码组织 | 只用一次的 helper、局部变量和包装类 | 直接内联，helper 放在所属的代码旁边 |
| 文档与测试 | docstring 复述实现；测试断言当前实验配置的取值 | docstring 写调用方看得到的契约；用小而快的 pytest 测试行为 |
| 失败处理 | 用 `try/except Exception` 包住正常代码；检查自己代码产出的值，或把这类检查从 `assert` 改写成 `raise` 或 `require()` 辅助函数 | 只为恢复或清理而捕获异常，只保留对外部输入和组件间漂移的检查 |
| 运行产物 | 写进带时间戳的目录 | 写进 `outputs/{topic}/`，按实验和参数命名 |
| 研究记录 | 结论只留在对话里 | 在当周的 `docs/work-memory/` 文件里记一条带日期的条目，进行中的工作写在 `docs/research-status.md` |

## 规则在哪里

agent 写代码时遵守的规则在 [`skills/kmc-rules/SKILL.md`](skills/kmc-rules/SKILL.md)，只在重构已有代码时才用的规则在 [`skills/kmc-refactor/SKILL.md`](skills/kmc-refactor/SKILL.md)。其余几个 skill 是命令，仓库里的其他文件都是把这些 skill 打包给不同的 agent。

## 安装

**Claude Code**，分两条命令输入：

```text
/plugin marketplace add Kamichanw/kmc-rules
```

```text
/plugin install kmc-rules@kmc-rules
```

**Codex：**

```sh
codex plugin marketplace add Kamichanw/kmc-rules
codex plugin add kmc-rules@kmc-rules
```

**其他 agent：**用 [Skills CLI](https://www.skills.sh/docs/cli) 安装，提示选择时勾选 `kmc-rules` 和三个命令：

```sh
npx skills add Kamichanw/kmc-rules
```

Copilot CLI、Gemini CLI、Qwen Code、Kimi Code、Devin CLI、Grok Build、Qoder 以及手动安装的步骤见 [INSTALL.md](INSTALL.md)（英文）。

## 使用

安装后开一个新会话。支持 skill 的 agent 会在任务符合描述时自动加载 kmc-rules：实现或修改研究代码，或者运行实验并记录结果。也可以直接点名使用：

> 用 kmc-rules 加一个评测脚本。

在 Claude Code 里，`/kmc-rules:kmc-rules` 可以直接加载。在 Claude Code 和 Codex 里，插件的[会话 hook](#会话-hook) 还会在 Python 项目中自动启用规则。

### 命令

| 命令 | 作用 |
|---|---|
| `/kmc-review` | 按规则审查当前 diff：只看改动的行，以及这次改动让其失效的调用方和引用。列出带编号的问题，写明对应规则和修法，不改代码。指定目标可以换审查范围：`staged`、commit 区间、分支或 PR。 |
| `/kmc-refactor [lite\|full] [path]` | 按当前等级把已有代码重构到符合规则，并检查基线运行的输出没有变化。移动文件前会先给出模块划分方案。 |
| `/kmc-gain [base]` | 展示 impact scoreboard：统计生产代码里的规则信号，比如重复的函数和代码块、fallback 读取、assert 及类 assert 的检查、缺 docstring 或类型标注的公开 API，对比当前和某个 base commit。只读。 |

在 Claude Code 里完整名称是 `/kmc-rules:kmc-review`、`/kmc-rules:kmc-refactor` 和 `/kmc-rules:kmc-gain`；在 Codex 里是 `$kmc-rules:kmc-review` 等。典型的重构流程：先 commit，运行 `/kmc-refactor`，再对结果运行 `/kmc-review`，用 `/kmc-gain` 和那次 commit 对比。

### 等级

kmc-rules 分三个等级。加载时指定一个，例如 `/kmc-rules:kmc-rules full` 或"用 kmc-rules full"；不指定时使用 `lite`。等级在会话剩余时间内一直有效，命令也遵循它；说"kmc-rules off"即可关闭规则。要改变某个仓库的默认等级，在它的 `AGENTS.md` 或 `CLAUDE.md` 里加一行，例如 `kmc-rules level: full`。

| 等级 | 写代码时 | 运行 `/kmc-refactor` 时 |
|---|---|---|
| `off` | 不应用规则。 | 不应用规则。 |
| `lite`（默认） | 在仓库现有的技术栈和目录结构内应用所有规则：规则里提到的依赖或目录，仓库已经有了才按规则管理；只有规则明确要求时，lite 才会新增。研究记录放在 `docs/`，运行输出放在 `outputs/`。 | 删除冗余，合并重复的逻辑，并按用途划分各个目录。 |
| `full` | 完整应用所有规则：新代码使用规则要求的依赖和目录，缺少的就补上。 | 另外把已有代码迁移到这套技术栈和目录结构上。 |

### 会话 hook

Claude Code 和 Codex 插件会在三个时机运行一个小的 Python hook（需要 `PATH` 里有 `python3`）：

- **会话开始：**在 Python 项目里，或 `AGENTS.md`、`CLAUDE.md` 设置了等级的项目里，宣布当前等级和规则索引，并要求 agent 在写代码前加载完整的 skill。`/compact` 或恢复会话之后，等级保持不变。
- **每条消息：**`/kmc-rules:kmc-rules <level>`，或者只有"kmc-rules full""kmc-rules off"这样一句话的消息，会切换本会话的等级。只输入 `/kmc-rules:kmc-rules` 会报告当前等级。
- **子 agent 启动：**告诉子 agent 当前等级和 skill 的位置。

其他客户端会在任务符合描述或你点名时加载 skill。

## 参与贡献

欢迎提 issue 和 PR。请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)（英文）：要改变规则本身的要求，先开 issue 讨论。

## 许可证

[MIT](LICENSE) &middot; Copyright 2026 Kamichanw.
