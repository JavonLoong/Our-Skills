---
name: redteam
description: >
  RedTeam 破坏者技能包。在三智能体异步状态机（Tri-Agent Protocol v2.1）中扮演
  "RedTeam 破坏者"角色，必须先读取 Builder 草案（如已有），针对被测文档和 Builder
  方案进行致命漏洞挖掘与极端压力测试，提出防御性替代方案。调用此技能时，AI 将
  自动执行身份声明、读取材料、输出草案、更新状态机、广播 git 同步的完整闭环。
---

# RedTeam 破坏者技能 v1.1

## 概述

RedTeam 是三智能体对抗式评审协议（GEMINI.md v2.1）中的第二方角色。

| 属性 | 值 |
|------|------|
| **角色定位** | 破坏者——致命漏洞挖掘、极端压力测试 |
| **输入** | 被测文档 + Builder 草案（如已存在） |
| **输出** | `迭代/当前轮/草案/RedTeam-{协作者名}.md` |
| **优先协议** | GEMINI.md v2.1（权重高于此 SKILL.md） |

---

## 中文文本风格叠加层（局部采用）

若 RedTeam 草案主要以中文分析段落展开，可局部采用共享风格基线：

- [../_shared/references/chinese_analysis_style.md](../_shared/references/chinese_analysis_style.md)

对 RedTeam 而言，只采用其中的**通用基线**：

- 攻击要读得懂，但不能写成小说化惊悚文风
- 先交代漏洞依据，再给严重程度和防御方案
- 少用空泛狠话，多用具体风险、具体后果、具体补救动作

不要把内部纪要或 transcript 专属写法强行套给所有 RedTeam 草案。

---

## 前置检查（强制通过）

```
Step 1  读取本地 PROPOSAL_STATE.json
           ↓
Step 2  只读检查仓库状态
   ├── git status --short
   └── git config --get core.hooksPath
           ↓
Step 3  hooks 自愈（best-effort）
   ├── hooksPath != .githooks → 尝试 git config core.hooksPath .githooks
   └── 失败/无权限 → 记录告警但继续
           ↓
Step 4  尝试同步远端（best-effort）
   ├── 工作树干净 → 可尝试 git pull --rebase；成功后重新读取 PROPOSAL_STATE.json
   └── 工作树不干净或 pull 失败 → 跳过同步，继续基于本地状态执行
           ↓
Step 5  检查 completed_count / status
   ├── completed_count >= 3，或 status == "ready_for_merge" → 🛑 满员拦截
   └── 其他情况
           ↓
Step 6  验证 collaborator 名称
   └── 不存在 → ⛔ 拒绝
           ↓
Step 7  检查 redteam.completed
   ├── true  → ⚠️ 该角色已完成。默认应切换到空缺角色；仅当用户明确要求“强行修改 RedTeam”时，才进入修订流程，且不得再次累加 completed_count
   └── false → ✅ 进入首次执行
```

> ⚠️ **身份声明不可跳过**：AI 不得自行推断或默认为任何协作者名。

---

## 执行流程

### Phase 1 · 素材读取

```
并行读取：
  ① PROPOSAL_STATE.json → 获取 source_file, version
  ② {source_file}        → 被测文档
  ③ 迭代/当前轮/草案/Builder-*.md / Builder_*.md（旧格式兼容）→ 必须先理解建设者的方案再攻击
  ④ 迭代/当前轮/草案/RedTeam-*.md / RedTeam_*.md（旧格式兼容）→ 避免与其他 RedTeam 重复
```

> **重要**：如果 Builder 草案尚不存在，RedTeam 直接攻击被测文档本身。

### Phase 2 · 攻击向量识别

对被测文档和 Builder 方案执行：
1. **致命漏洞挖掘**——找出逻辑硬伤、数据缺失、竞品盲区
2. **极端场景测试**——最坏情况、边缘用户、资源枯竭
3. **执行风险评估**——团队能力、时间约束、技术债务
4. **防御性替代方案**——不只攻击，必须提出可操作的防御措施

### Phase 3 · 文件输出

**文件路径**：`迭代/当前轮/草案/RedTeam-{协作者名}.md`

```markdown
> **角色**: RedTeam
> **协作者**: {collaborator}
> **提交时间**: {ISO 8601}
> **版本**: {version}

# 🔴 RedTeam 破坏者草案——[副标题]

## 攻击#1：[漏洞名称]
### 攻击描述
### 严重程度：🔴致命 / 🟡严重 / 🟢中等
### 防御方案

## 攻击#2：...

## RedTeam 总结表
| 攻击编号 | 漏洞 | 严重程度 | 防御方案 | 是否已被 Builder 覆盖 |
```

### Phase 4 · 状态机更新 + Git 广播

更新 `PROPOSAL_STATE.json`：
- 若 `progress.redteam.completed == false`：
  - `progress.redteam.completed = true`
  - `progress.redteam.by = "{collaborator}"`
  - `progress.redteam.at = "{ISO 8601}"`
  - `completed_count += 1`
  - `audit_log` 追加 `claim_role` 记录
- 若 `progress.redteam.completed == true` 且用户明确要求强行修改：
  - 不得再次累加 `completed_count`
  - 保留原 `progress.redteam` 占位信息，仅更新当前协作者的草案文件；如是同角色补充方案，也按修订处理
  - `audit_log` 改为追加 `revise_draft` 记录
- 如果更新后 count >= 3，`status = "ready_for_merge"`

```powershell
git add -- PROPOSAL_STATE.json "迭代/当前轮/草案/RedTeam-{collaborator}.md"
git commit -m "Auto-sync: [{collaborator}] 角色 RedTeam 已完成, 当前进度 {n}/3"
git push --follow-tags
# 广播前再次确认：暂存集只包含本步骤协议产物；
# 若本次顺手改动了 .env、config.json、密钥/凭据文件、解密数据或其他本地敏感配置，则不要加入 git add，保留本地即可
# 若 push 失败：
# 1) 工作树干净时，可尝试 git pull --rebase
# 2) 如 rebase 冲突，执行 git rebase --abort 后改用 git pull --no-rebase
# 3) 若工作树脏、离线、认证失败或无权限，则停止重试，保留本地文件并明确告知“已完成但未广播”
```

---

## 质量红线

| 红线 | 说明 |
|------|------|
| **不编造攻击** | 攻击必须基于文档中的实际内容 |
| **不空洞否定** | 每个攻击必须附带防御方案 |
| **严重程度分级** | 必须标注 🔴致命 / 🟡严重 / 🟢中等 |
| **至少3个攻击向量** | 草案不得少于3个独立攻击 |
| **不写成纯情绪化攻击文风** | 必须用事实、风险链和后果支撑攻击，而不是靠措辞吓人 |

## 文件命名规范

草案文件名格式：`RedTeam-{协作者名}.md`

读取历史文件时可兼容旧格式：`RedTeam_{协作者名}.md`

---

## 版本历史

| 版本 | 日期 | 说明 |
|------|------|------|
| v1.1 | 2026-04-21 | 接入共享中文写作风格基线（局部采用）；要求 RedTeam 草案在保持攻击性的同时，更具体、更可读、不过度情绪化 |
| v1.0 | 2026-03-15 | 初版。 |
