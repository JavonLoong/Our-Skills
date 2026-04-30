---
name: wechat-capture
description: >
  微信聊天记录导出与读取技能包。从微信群聊和私聊中导出结构化聊天记录供 AI 分析。
  支持两种模式：数据库模式（结构化文本，可搜索）和截图模式（零侵入，纯图片）。
  当用户需要以下操作时触发此技能：
  (1) 读取/导出微信聊天记录
  (2) 分析微信群聊内容
  (3) 提取微信对话中的信息
  (4) 导出微信私聊/群聊为 HTML
  (5) 任何涉及"微信""聊天记录""群聊"关键词的信息提取需求
---

# 微信聊天记录导出与读取

## 工具位置（完全自包含）

- **导出工具**: `scripts/wechat-capture-pkg/`（Python 包 v0.7.0，CLI + API）
- **解密工具**: `scripts/wechat-decrypt/`（内置，无需额外安装）

> ℹ️ 本 skill 不依赖任何外部目录（如 `工具/wechat-capture`），可在任意新电脑/任意 agent 中独立运行。

## 前置条件

### 安装检查

每次使用前运行（会自动校验版本和来源是否与 skill 内置包一致）：

```bash
py -3 <skill_dir>/scripts/ensure_installed.py
```

如需补装可选依赖：

```bash
py -3 <skill_dir>/scripts/ensure_installed.py --extras voice
py -3 <skill_dir>/scripts/ensure_installed.py --extras ai
py -3 <skill_dir>/scripts/ensure_installed.py --extras all
```

### 环境要求

- Windows + 微信 PC 版（4.x / xwechat） + Python 3.8+（Windows 上建议用 `py -3` 作为稳定入口）
- **数据库模式**额外需要：管理员权限（首次提取密钥时）
- **语音转写**需要：`py -3 <skill_dir>/scripts/ensure_installed.py --extras voice`
- **AI 能力**需要：`py -3 <skill_dir>/scripts/ensure_installed.py --extras ai`
  - `OpenAI` 兼容接口：依赖 `openai`
  - `Gemini` 原生接口：依赖 `google-genai`

## 模式选择

| 需求 | 推荐模式 |
|------|----------|
| AI 阅读/分析聊天内容 | **数据库模式** |
| 仅归档保存截图 | 截图模式 |
| 群聊消息分析 | **数据库模式** |

## ⚠️ 多人协作机制（GitHub 项目必读）

本 skill 内置**自动协作者检测**，解决多人在同一 GitHub 仓库中导出聊天记录时的文件冲突问题。

### 工作原理

1. **自动检测**（默认行为）：`export()` 的 `collaborator` 参数默认为 `"auto"`，会自动从以下来源推断当前协作者身份：
   - 环境变量 `WECHAT_CAPTURE_COLLABORATOR`
   - `PROPOSAL_STATE.json` 协作者注册表 × `git user.name` 匹配
   - 回退到 `git user.name` 或 OS 用户名
2. **目录隔离**：检测到协作者后，输出目录自动变为 `微信聊天导出结果/<协作者名>/私聊|群聊/<联系人>/`
3. **gitignore**：`微信聊天导出结果/` 已加入 `.gitignore`，导出数据不入 git

### AI 调用规范

**AI 调用此 skill 时无需手动传 `collaborator` 参数**——默认 `"auto"` 会自动处理。导出结果按协作者隔离，互不干扰。

如果需要覆盖自动检测：
```python
# 显式指定协作者
result = database_export("联系人名", collaborator="魁煞")

# 禁用隔离（所有人共享同一目录）
result = database_export("联系人名", collaborator=None)
```

## 数据库模式（推荐）

### 核心命令

> ⚠️ PowerShell 上禁止用 `python -c` 内联代码，必须用 CLI 命令或临时 .py 脚本。

```bash
# 导出单个联系人（自动发现 + 含图片）
py -3 -m wechat_capture db "联系人名" -o "./output" --images

# 列出所有可导出联系人（JSON 格式，含 username 唯一标识）
py -3 -m wechat_capture list --json

# 批量导出（按类型筛选）
py -3 -m wechat_capture batch --type private -o "./output"

# 协作者隔离模式（避免 git 冲突）
py -3 -m wechat_capture db "联系人名" -o "./output" --collaborator "魁煞"
```

安装后如果 shell 已注册 console script，也可以使用等价命令 `wechat-capture ...`。

### CLI 参数一览

**database / db 子命令：**

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `contact` | 联系人名/群名 | 必填 |
| `-o, --output-dir` | 输出目录 | `./微信聊天导出结果` |
| `-d, --db-dir` | 解密目录（**无效路径会报错，不会静默回退**） | 自动 |
| `--images` | 解密图片 | 关闭 |
| `--voice` | 提取语音 | 关闭 |
| `-f, --format` | `html` / `txt` / `both` | `both` |
| `--image-mode` | `path`(默认) / `inline` / `placeholder` | `path` |
| `--collaborator` | 协作者名（输出目录下加子目录隔离） | `auto` |

**list / ls 子命令：**

| 参数 | 说明 |
|------|------|
| `--type` | `private` / `group` |
| `--keyword` | 关键词过滤 |
| `--json` | JSON 格式输出（含 username 唯一标识 + 类型） |

**batch 子命令：**

| 参数 | 说明 |
|------|------|
| `--type / --keyword` | 同 list |
| `--workers` | 并行数 |
| `--collaborator` | 协作者名 |

### Python API

```python
from wechat_capture import database_export, list_contacts, batch_export

# 单联系人导出
result = database_export("联系人名", output_dir="./output", enable_images=True)

# 列出联系人
contacts = list_contacts()  # 返回 [{name, username, type, has_messages}, ...]

# 批量导出（内部使用 username 稳定标识，不会因重名导错）
results = batch_export(filter_type="group", output_dir="./output")

# 协作者隔离
result = database_export("联系人名", collaborator="魁煞")
```

### 返回值结构

```python
{
    "contact_name": str,
    "username": str,          # 微信内部唯一标识
    "messages": [(timestamp, is_me, text, msg_type), ...],  # 稳定 4 元组
    "messages_full": [...],   # 可选：富信息元组，供 HTML / 文件 / 图片扩展使用
    "stats": {"me_count", "them_count", "first_date", "last_date", "total"},
    "file_stats": {"total", "copied", "missing", "errors"},  # 始终存在
    "output_dir": str,
    "html_path": str,         # 仅当 output_format 为 html / both 时存在
    "txt_path": str,          # 仅当 output_format 为 txt / both 时存在
    "image_stats": {...},     # 可选：仅 enable_images 时存在
    "voice_stats": {...},     # 可选：仅 enable_voice 时存在
    "missing_attachments": str,  # 可选：仅有缺失附件时存在
}
```

`msg_type`: `"text"` | `"meta"` | `"file"` | `"system"`

### 联系人匹配规则

- **精确匹配**: 完全一致直接返回
- **子串匹配 1 个**: 返回
- **子串匹配多个**: 抛 ValueError（fail closed，含候选列表）
- **显式 --db-dir 无效**: 直接报错，不静默回退

### 自动发现流程

1. 查找 skill 内置的 `scripts/wechat-decrypt/decrypted/` → 增量解密检测
2. 无已解密数据 → 查找加密库 → 自动解密（需微信运行中）
3. 从路径推断 self_wxid + 联系人缓存

## 截图模式

仅在用户明确要求截图归档时使用（AI 无法直接读取图片文本）。

```bash
py -3 -m wechat_capture ss "联系人名" -o "./output" --max-scroll 200
```

返回值含 `truncated: bool`，到达页数上限时为 True 并附带警告。

## 常见问题

| 错误 | 解决 |
|------|------|
| `Contact not found` | 尝试不同写法（备注名/昵称/群名） |
| `显式指定的解密目录无效` | 检查 --db-dir 路径正确性，或去掉该参数让 skill 自动发现 |
| `wechat-decrypt 解密失败` | 启动微信 + 管理员权限 |
| `pilk` / `pysilk` 导入失败 | `pip install -e ".[voice]"` |
