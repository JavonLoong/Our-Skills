---
name: builder
description: >
  Builder 建设者技能包。在三智能体异步状态机（Tri-Agent Protocol v2.1）中扮演
  "Builder 建设者"角色，针对被测文档提出主流、高可行性的正向评价与建设性优化方案。
  调用此技能时，AI 将自动执行身份声明、读取材料、输出草案、更新状态机、广播 git
  同步的完整闭环。
---

# Builder 建设者技能 v1.1

## 概述

Builder 是三智能体对抗式评审协议（GEMINI.md v2.1）中的第一方角色。

| 属性 | 值 |
|------|------|
| **角色定位** | 建设者——主流、高可行性的正向优化方案 |
| **输入** | 被测文档（source_file） |
| **输出** | `迭代/当前轮/草案/Builder-{协作者名}.md` |
| **优先协议** | GEMINI.md v2.1（权重高于此 SKILL.md） |

---

## 中文文本风格叠加层（局部采用）

若 Builder 草案主要是中文连续文本，而不是纯表格或纯要点，可局部采用共享风格基线：

- [../_shared/references/chinese_analysis_style.md](../_shared/references/chinese_analysis_style.md)

对 Builder 而言，只采用其中的**通用基线**即可：

- 可读，但不写成小说
- 先举事实、案例或文献，再下判断
- 少用空泛咨询腔，多写具体优化动作
- 让每条建议都像真能执行，而不是口号

不要把 transcript / 内部决策纪要的专属规则强行套到 Builder 草案里。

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
   ├── completed_count >= 3，或 status == "ready_for_merge"
   │       → 🛑 满员拦截（见 GEMINI.md §0）
   └── 其他情况
           ↓
Step 6  验证 collaborator 名称存在于 collaborators 注册表
   └── 不存在 → ⛔ 拒绝
           ↓
Step 7  检查 builder.completed
   ├── true  → ⚠️ 该角色已完成。默认应切换到空缺角色；仅当用户明确要求“强行修改 Builder”时，才进入修订流程，且不得再次累加 completed_count
   └── false → ✅ 进入首次提交流程
```

> ⚠️ **身份声明不可跳过**：即使当前对话上下文中已知协作者身份，也必须明确确认。AI 不得自行推断或默认为任何协作者名。

---

## 执行流程

### Phase 1 · 素材读取

```
并行读取：
  ① PROPOSAL_STATE.json → 获取 source_file, version
  ② {source_file}        → 被测文档
  ③ 迭代/当前轮/草案/Builder-*.md / Builder_*.md（旧格式兼容）→ 避免与其他 Builder 重复
```

### Phase 2 · 方案生成

针对被测文档提出：
1. **正向评价**：肯定文档中已经做得好的部分
2. **建设性优化**：具体、可操作的改进方案
3. **数据支撑**：真实学术文献或行业案例
4. **优先级标注**：P0/P1/P2

### Phase 3 · 文件输出

**文件路径**：`迭代/当前轮/草案/Builder-{协作者名}.md`

```markdown
> **角色**: Builder
> **协作者**: {collaborator}
> **提交时间**: {ISO 8601}
> **版本**: {version}

# 🟢 Builder 建设者草案——[副标题]

## 一、正向评述
...

## 二、建设性优化方案
...

## 三、数据与文献支撑
...

## Builder 总结表
| 模块 | 评价 | 优化建议 | 优先级 |
```

### Phase 4 · 状态机更新

更新 `PROPOSAL_STATE.json`：
- 若 `progress.builder.completed == false`：
  - `progress.builder.completed = true`
  - `progress.builder.by = "{collaborator}"`
  - `progress.builder.at = "{ISO 8601}"`
  - `completed_count += 1`
  - `audit_log` 追加 `claim_role` 记录
- 若 `progress.builder.completed == true` 且用户明确要求强行修改：
  - 不得再次累加 `completed_count`
  - 保留原 `progress.builder` 占位信息，草案文件按当前协作者文件名更新；如是同角色补充方案，也按修订处理
  - `audit_log` 追加 `revise_draft` 记录
- 如果更新后 count >= 3，`status = "ready_for_merge"`

### Phase 5 · Git 广播（默认尝试，失败可降级）

```
git add -- PROPOSAL_STATE.json "迭代/当前轮/草案/Builder-{collaborator}.md"
git commit -m "Auto-sync: [{collaborator}] 角色 Builder 已完成, 当前进度 {n}/3"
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
| **不编造文献** | 所有学术引用必须真实可查 |
| **建议可操作** | 每条优化必须具体到"做什么、怎么做、预期效果" |
| **优先级分明** | 必须区分 P0/P1/P2 |
| **不写成空泛咨询腔** | 不要只写“赋能、抓手、体系化”等空话而没有具体动作 |

---

## 文件命名规范

草案文件名格式：`Builder-{协作者名}.md`

读取历史文件时可兼容旧格式：`Builder_{协作者名}.md`

示例：
- `Builder-魁煞.md`
- `Builder-patmos.md`
- `Builder-javonlong.md`

同一角色允许多人提交，文件名中的协作者名自动去重。

---

## 版本历史

| 版本 | 日期 | 说明 |
|------|------|------|
| v1.1 | 2026-04-21 | 接入共享中文写作风格基线（局部采用）；要求 Builder 草案在保持结构的同时提升可读性，避免空泛咨询腔 |
| v1.0 | 2026-03-15 | 初版。 |
