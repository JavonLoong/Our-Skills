# Bootstrap Checklist

## 目标场景

用户在另一台电脑或新笔记本上：

- 已登录同一个 `Codex` 账号
- 已拿到 `step_by_step` 仓库
- 想恢复并运行仓库里的四个 agent 及交互机制

## 结论边界

- `同一个 Codex 账号`：只足以恢复登录态
- `不能自动同步的`：`~/.codex` 本地配置、GitHub 凭据、MCP secrets、机器级依赖
- `能通过仓库重建的`：skills、规则、状态机、Git hooks、仓库级启动脚本

## 推荐命令

### Windows

```powershell
git clone <repo-url>
cd step_by_step
powershell -ExecutionPolicy Bypass -File .\setup_codex_workspace.ps1
```

### macOS / Linux

```sh
git clone <repo-url>
cd step_by_step
sh ./setup_codex_workspace.sh
```

## 初始化脚本当前会做什么

- 把仓库里的 `.agents/skills/` 安装到 `~/.codex/skills/`
- 把当前仓库路径写入 `~/.codex/config.toml`
- 把仓库标记为 trusted project
- 把 Git hooks 路径重新指到 `.githooks/`

## 跟着仓库走的关键部分

- `.agents/skills/`
- `PROPOSAL_STATE.json`
- `.cursorrules`
- `.windsurfrules`
- `.trae/rules/project_rules.md`
- `.github/copilot-instructions.md`
- `.githooks/`

## 仍要本机单独补的部分

- GitHub push 凭据
- API keys / MCP secrets
- Python / Node / npx / LaTeX 等运行时
- 任何用户目录下、又没有仓库化的配置

## 如果还想开启自动推送 GitHub

Windows 上在仓库根目录再运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_auto_sync.ps1
```

这一步依赖：

- 本机能正常 `git push`
- 仓库已有干净工作区或已处理首次启动保护

## 常见卡点

### 1. 已登录 Codex，但 skill 没出现

优先检查：

- 是否真的运行过 `setup_codex_workspace.ps1` 或 `setup_codex_workspace.sh`
- `~/.codex/skills/` 下是否已有 `step_by_step-*` 技能目录

### 2. 仓库打开了，但状态机机制不工作

优先检查：

- `git config --get core.hooksPath` 是否为 `.githooks`
- 当前仓库是否被写入 `~/.codex/config.toml` 的 trusted project

### 3. 自动同步没推上去

优先检查：

- 本机有没有 GitHub 凭据
- 是否触发了首次启动保护
- 远端连接是否正常
