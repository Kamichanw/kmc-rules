<h1 align="center">kmc-rules</h1>

<p align="center">
  <em>Kamichanw 写给 coding agent 的 Python 代码规范。</em>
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

kmc-rules 是一个 Agent Skill，把 Kamichanw 写 Python 项目的约定教给 coding agent：入口和配置怎么组织、接口怎么修改、代码怎么划分和测试、产物和记录放在哪里。目标是让代码保持直接、可配置、可追溯。

## 它会改变什么

| 方面 | 不再这样做 | kmc-rules 的要求 |
|---|---|---|
| 配置与入口 | 用 `cfg.get("lr", 1e-4)` 掩盖缺失的必填值、重复写配置默认值，或把逻辑堆在入口里 | 入口保持薄（CLI 用 Click，复杂可配置实验用 Hydra + `configs/`，其余用普通类型化默认值）、边界处统一校验、必填值直接读取 |
| 接口 | 为旧代码或旧产物保留兼容层或旧版读取逻辑 | 更新全部调用方并删除旧路径（单活契约；若需用新代码读取旧产物，手动将旧产物重写到新 schema）；仅对有外部调用方的公开 API 保留弃用或迁移路径 |
| 代码组织 | 无意义的透传包装、几行简单逻辑的过度抽离、多余局部变量、混杂多职责的大模块，或过于细碎的模块与子包 | 保持直接（简单几行逻辑优先就地书写而非抽成零碎 helper），按语义职责组织高内聚模块与子包，通用工具保持为无业务依赖的叶子模块 |
| 风格与文档 | 缺少统一格式化、长多阶段函数未分段、自定义配置与特殊设计缺少注释，或 docstring 复述实现 | Ruff 格式化/检查、长多阶段函数用编号注释（`# 1. ...`）概括阶段、为自定义配置与非显而易见的设计写简明注释，以及面向调用方契约的 docstring |
| 测试 | 断言配置默认值，或改完入口未实际运行 | 快而独立的 pytest 行为测试，以及对改动入口的实际冒烟运行 |
| 失败处理 | 用 `try/except Exception` 包住正常代码；对已校验内部值做冗余检查 | 只为恢复或清理而捕获异常，只检查外部输入、组件间漂移及会静默算错的不变量 |
| 运行产物 | 带时间戳的输出目录，或把一次性临时产物混进持久输出路径 | 仅跨会话长期工作写入按任务、实验或参数命名的 `outputs/{topic}/`（一次性产物放到临时目录或指定路径） |
| 记录 | 跨会话结论或破坏性变更只留在对话里 | 用 `docs/`（或 `docs/wiki/`）维护当前文档，跨会话长期工作使用 `docs/status.md` 与 `docs/work-memory/` |

## 规则在哪里

agent 写代码时遵守的规则在 [`skills/kmc-rules/SKILL.md`](skills/kmc-rules/SKILL.md)（运行产物与记录规则在 [`skills/kmc-rules/records.md`](skills/kmc-rules/records.md)），重构已有代码时使用的规则和命令在 [`skills/kmc-refactor/SKILL.md`](skills/kmc-refactor/SKILL.md)。仓库里的其他文件都是把这两个 skill 打包给不同的 agent。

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

**其他 agent：**用 [Skills CLI](https://www.skills.sh/docs/cli) 安装，提示选择时勾选 `kmc-rules` 和 `kmc-refactor`：

```sh
npx skills add Kamichanw/kmc-rules
```

Copilot CLI、Gemini CLI、Qwen Code、Kimi Code、Devin CLI、Grok Build、Qoder 以及手动安装的步骤见 [INSTALL.md](INSTALL.md)（英文）。

## 使用

安装后开一个新会话。支持 skill 的 agent 会在任务符合描述时自动加载 kmc-rules：实现或修改 Python 代码，或者运行实验并记录结果。也可以直接点名使用：

> 用 kmc-rules 加一个评测脚本。

在 Claude Code 里，`/kmc-rules:kmc-rules` 可以直接加载。在 Claude Code 和 Codex 里，插件的[会话 hook](#会话-hook) 还会在 Python 项目中自动启用规则。

### 命令

| 命令 | 作用 |
|---|---|
| `/kmc-refactor [lite\|full] [path]` | 在不改变行为的前提下按规则重构已有代码，并通过基线（测试、冒烟检查或临时目录中的小规模运行）验证。移动文件前会先给出结构调整方案。 |

在 Claude Code 里完整名称是 `/kmc-rules:kmc-refactor`；在 Codex 里是 `$kmc-rules:kmc-refactor`。运行 `/kmc-refactor` 前建议先 commit，方便以干净的基线对比改动。

### 等级

kmc-rules 分三个等级。加载或切换时指定一个，例如 `/kmc-rules:kmc-rules full` 或"用 kmc-rules full"；未指定时默认使用 `lite`。等级在会话剩余时间内一直有效，`/kmc-refactor` 也遵循它；说"kmc-rules off"即可关闭规则。要设置某个仓库的默认等级，可在 `AGENTS.md` 或 `CLAUDE.md` 里加上 `kmc-rules level: full`。

| 等级 | 写代码时 | 运行 `/kmc-refactor` 时 |
|---|---|---|
| `off` | 不应用规则。 | 默认按 `lite` 运行（除非传入等级参数）。 |
| `lite`（默认） | 在仓库现有的技术栈和目录结构内应用所有规则：规则里提到的依赖或目录，仓库已经有了才按规则管理；只有规则明确要求时，lite 才会新增。 | 删除冗余，合并重复的逻辑，并按职责划分各个目录。 |
| `full` | 完整应用所有规则：新代码在适用处使用规则提到的依赖和目录，缺少的就补上。 | 另外在适用处把已有代码迁移到标准依赖和目录结构上。 |

产物与记录规范见 [`records.md`](skills/kmc-rules/records.md)：当前文档放在 `docs/`（或 `docs/wiki/`），而 `docs/status.md`、`docs/work-memory/` 与 `outputs/{topic}/` 仅用于跨会话长期工作（一次性的单会话任务不需要写 status 或 work-memory，临时产物放到临时目录或指定路径即可）。work-memory 条目只需填写 `Status` 和简明结论（不适用字段可省略），`docs/status.md` 按需链接相关周记，不必机械镜像每个周记文件。

### 会话 hook

Claude Code 和 Codex 插件会在三个时机运行一个小的 Python hook（需要 `PATH` 里有 `python3`）：

- **会话开始：**在 Python 项目里，或 `AGENTS.md`、`CLAUDE.md` 设置了等级的项目里，宣布当前等级和规则索引，并要求 agent 在写代码前加载完整的 skill。`/compact` 或恢复会话之后，会保留原有的等级。
- **每条消息：**`/kmc-rules:kmc-rules [lite|full|off]`，或者只有"kmc-rules full""kmc-rules off"这样一句话的消息，会切换本会话的等级。只输入 `/kmc-rules:kmc-rules` 会报告当前等级。
- **子 agent 启动：**告诉子 agent 当前等级和 skill 的位置。

其他客户端会在任务符合描述或你点名时加载 skill。

## 参与贡献

欢迎提 issue 和 PR。请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)（英文）：要改变规则本身的要求，先开 issue 讨论。

## 许可证

[MIT](LICENSE) &middot; Copyright 2026 Kamichanw.
