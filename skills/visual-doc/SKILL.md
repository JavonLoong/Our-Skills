---
name: visual-doc
description: 将结构化或非结构化的信息需求转化为“信息图 / 幻灯片”风格的单页排版 PDF。常用于行动计划制定、考察手册、关键内容汇报。生成的每一页聚焦一个核心主题，大量使用大号字体、TikZ 卡片矩阵、思维导图、分类树、流程图等高视觉冲击力的元素布局。
---

# 视觉化文档渲染 (Visual Doc)

本技能将用户的文本需求转化为全彩的、高视觉冲击力的 PDF 文档。与常规报告不同，本技能生成的每一页就像一张独立的汇报幻灯片或海报，放弃传统的长篇文本，转而采用卡片、思维导图、流程图和图标矩阵来传递信息。

## 工作流 (Workflow)

当你被要求利用文本或思路“生成视觉化文档”、“做成一页一页直观的 PDF”时，遵循以下步骤：

### 阶段 1：内容规划与页面分配

1.  仔细分析用户的意图和源材料。
2.  将内容划分为独立的逻辑块，决定每一页的主题。一页只讲一件事。
3.  阅读 `references/page_types.md` 和 `references/visual_elements.md`。为每一页分配最适合呈现该内容的版式或图表模型（例如：流程图展现时间线，树状图展现层级，对比卡片展示优劣势）。

### 阶段 2：LaTeX 代码组装

1.  在目标目录下创建一个新的 `.tex` 文件。
2.  **必须插入 Preamble**：将 `assets/preamble_template.tex` 的内容复制到文件头部。这包含了所有必须的颜色系统、全页布局预设和节点样式。
3.  逐页使用 `\clearpage` 分隔，并在每一页的最外层使用基于 `\begin{tikzpicture}[remember picture, overlay]` 的绝对定位方式进行布局。
4.  请详细查阅并**直接复用** `references/page_types.md` 和 `references/visual_elements.md` 里的参考代码。

### 阶段 3：自查与避坑

1.  在写入最终代码前，**必须**查阅 `references/tikz_pitfalls.md`。
2.  务必确保：不要出现 `tikzpicture` 环境嵌套；避免因为带有小数点的节点命名（如 `c1.5`）造成错误；处理 xcolor 不稳定的解析传递问题。

### 阶段 4：编译与修正

1.  使用 `xelatex -interaction=nonstopmode <filename>.tex` 进行编译。
2.  如果报错，读取 log 文件中的致命错误并使用文件修改工具局部修正。直到退出码为 0 或只有可以被忽略的警告（例如字体替代警告）。

## 参考资源 (References)

- **[page_types.md](references/page_types.md)**：标准页面版式（封面、目标定位、分栏对照、网格等）。
- **[visual_elements.md](references/visual_elements.md)**：复杂图表元素（思维导图、层级树、流程等）。
- **[tikz_pitfalls.md](references/tikz_pitfalls.md)**：TikZ 中常见的、会导致渲染空白或报错的陷阱大全。

## 附件资源 (Assets)

- **[preamble_template.tex](assets/preamble_template.tex)**：提供视觉化框架的基础前置代码配置。
