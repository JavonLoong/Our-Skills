---
name: codex-laptop-bootstrap
description: 处理 `step_by_step` 仓库在新笔记本、新电脑、或新安装 Codex 后的恢复与启动问题。用于回答或执行这类请求：用户已登录同一个 Codex 账号，但想知道如何在另一台机器上恢复并运行仓库里的四个 agent 与交互机制；用户要确认哪些配置能跟着仓库走、哪些仍需本机手动补；用户要求实际执行仓库内的 Codex 初始化脚本、Git hooks 安装或自动同步初始化。
---

# Codex Laptop Bootstrap

## Overview

用这个 skill 处理 `step_by_step` 在新机器上的恢复问题，尤其是回答：

- 登录同一个 `Codex` 账号后，还需要做什么
- 怎样恢复四个 agent 和状态机/交互机制
- 哪些内容会跟着仓库自动恢复
- 哪些本地配置、密钥和凭据不会自动同步

这个 skill 的重点不是泛泛讲 Codex，而是围绕当前仓库的实际恢复路径回答。

## Workflow

### 1. 先把边界讲清楚

先明确告诉用户：

- 同一个 `Codex` 账号通常只能带走登录态
- 机器本地的 `~/.codex`、Git 凭据、MCP 密钥、环境依赖，不会因为账号登录自动同步
- 这个仓库已经内置了恢复脚本，可以把大部分“仓库内可恢复的机制”重新装回新机器

不要把“同账号登录”说成“会自动恢复全部本地配置”。

### 2. 只围绕当前仓库的关键文件回答

优先参考这些文件：

- 仓库根目录的 [setup_codex_workspace.ps1](setup_codex_workspace.ps1)
- 仓库根目录的 [setup_codex_workspace.sh](setup_codex_workspace.sh)
- 仓库根目录的 [setup_git_hooks.sh](setup_git_hooks.sh)
- 仓库根目录的 [README.md](README.md)
- 仓库根目录的 [PROPOSAL_STATE.json](PROPOSAL_STATE.json)
- 仓库内的 `.agents/skills/`

如需更具体的仓库事实，读取 [references/bootstrap-checklist.md](references/bootstrap-checklist.md)。

### 3. 默认给出最短可执行路径

如果用户是在问“我现在在新笔记本上该怎么做”，默认按这个顺序回答：

1. `git clone` 仓库
2. 进入仓库目录
3. 运行 `setup_codex_workspace.ps1` 或 `setup_codex_workspace.sh`
4. 确认该机器已经具备 GitHub push 凭据
5. 如需自动上传 GitHub，再运行 `setup_auto_sync.ps1`

优先给用户一条能直接照着做的路径，而不是长篇解释 Codex 原理。

### 4. 明确区分“能恢复的”和“不能自动恢复的”

回答时最好拆成两类：

- `会跟着仓库恢复的`
- `仍需本机单独补的`

至少要覆盖：

- 会恢复：skills、状态机文件、规则文件、Git hooks
- 不会自动恢复：GitHub 凭据、密钥、MCP secrets、机器级依赖

### 5. 如果用户让你直接操作

当用户不是单纯询问，而是要你“现在就帮我在这台机器上配好”时：

- 在仓库根目录运行对应的初始化脚本
- 总结脚本已完成的动作
- 明确提醒用户仍需单独补的密钥或凭据

如果当前机器是 Windows，优先使用 PowerShell 脚本；否则使用 shell 脚本。

### 6. 回答风格

优先给出：

- 一句结论
- 一段最短操作步骤
- 一段边界说明

不要把回复写成抽象的产品介绍。

## Reference Usage

需要仓库专属细节时，读取：

- [references/bootstrap-checklist.md](references/bootstrap-checklist.md)

这个 reference 只在需要列出：

- 具体命令
- 具体会恢复哪些文件
- 常见失败点
- 自动同步的补充步骤

时再加载，不必每次都展开。
