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
| 接口与重构 | 保留旧签名作为兼容层 | 更新所有调用方，删掉旧路径 |
| 代码组织 | 只用一次的 helper、局部变量和包装类 | 直接内联，helper 放在所属的代码旁边 |
| 文档与测试 | docstring 复述实现；测试断言当前实验配置的取值 | docstring 写调用方看得到的契约；用小而快的 pytest 测试行为 |
| 失败处理 | 用 `try/except Exception` 包住正常代码；反复检查自己代码产出的值 | 只为恢复或清理而捕获异常，其余让 traceback 直接抛出 |
| 运行产物 | 写进带时间戳的目录 | 写进 `outputs/{topic}/`，按实验和参数命名 |
| 研究记录 | 结论只留在对话里 | 在当周的 `docs/work-memory/` 文件里记一条带日期的条目，进行中的工作写在 `docs/research-status.md` |

## 规则在哪里

kmc-rules 只有一个文件：[`skills/kmc-rules/SKILL.md`](skills/kmc-rules/SKILL.md)。仓库里的其他文件都是把它打包给不同的 agent。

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

**其他 agent：**用 [Skills CLI](https://www.skills.sh/docs/cli) 安装：

```sh
npx skills add Kamichanw/kmc-rules --skill kmc-rules
```

Copilot CLI、Gemini CLI、Qwen Code、Kimi Code、Devin CLI、Grok Build、Qoder 以及手动安装的步骤见 [INSTALL.md](INSTALL.md)（英文）。

## 使用

安装后开一个新会话。支持 skill 的 agent 会在任务符合描述时自动加载 kmc-rules：实现、重构或审查研究代码，或者运行实验并记录结果。也可以直接点名使用：

> 用 kmc-rules 重构当前的 codebase。

在 Claude Code 里，`/kmc-rules:kmc-rules` 可以直接加载。kmc-rules 只安装这个 skill，不会添加常驻规则或 hook。

## 参与贡献

欢迎提 issue 和 PR。请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)（英文）：要改变规则本身的要求，先开 issue 讨论。

## 许可证

[MIT](LICENSE) &middot; Copyright 2026 Kamichanw.
