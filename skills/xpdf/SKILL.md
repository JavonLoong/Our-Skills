---
name: xpdf
description: >
  三版PDF生成器。当用户要求生成PDF、做汇报材料、写技术报告、或制作演示文档时使用此技能。
  同时生成三个版本的LaTeX源码和PDF：
  (1) 竖版报告——A4竖版传统报告格式，适合打印和存档
  (2) 横版PPT——16:9 Beamer演示文稿，适合投屏和组会汇报
  (3) 大白话解释版——A4横版+蓝色术语解释框，每个专业术语都用大白话解释，适合不懂技术的人阅读和背诵汇报话术
  触发词：做成PDF、生成PDF、汇报材料、做个PPT、帮我做报告
---

# xpdf — 三版PDF生成器

## 工作流程

收到用户的内容后，按以下步骤生成三个版本的PDF：

### Step 1: 分析内容
1. 提取核心信息：标题、作者、日期、正文内容
2. 识别所有专业术语（为解释版准备）
3. 确定输出目录（与源内容同级或用户指定的目录）

### Step 2: 生成三个 .tex 文件

参考模板在 `assets/` 目录下，避坑规则在 `references/latex_pitfalls.md`。

#### 文件1：`{名称}_竖版.tex`
- 基于 `assets/portrait_template.tex`
- A4竖版，12pt正文，article类
- 包含完整的技术细节、表格、公式
- 适合存档和打印

#### 文件2：`{名称}_横版.tex`
- 基于 `assets/landscape_template.tex`
- 16:9 Beamer演示文稿
- 每页一个主题，大量TikZ可视化
- **关键**：所有TikZ style必须在preamble中定义，不能用`#1`参数化（Beamer冲突）
- **关键**：不要在frame中使用lstlisting，改用`{\ttfamily ...}`
- 适合投屏汇报

#### 文件3：`{名称}_解释版.tex`
- 基于 `assets/explained_template.tex`
- A4横版 article+landscape（不是Beamer，因为要用tcolorbox）
- 使用 `\begin{termbox}{术语名}...` 蓝色框解释每个专业术语
- 术语解释规则：
  - 每个初次出现的专业术语都必须有termbox
  - 用大白话解释，假设读者零基础
  - 包含类比（如「向量数据库像聪明的图书管理员」）
  - 包含「汇报时你可以说」的话术建议
- 包含汇报话术（`\begin{quote}\kaishu ...`）
- 包含「可能被问的问题+回答」
- 适合背诵和准备汇报

### Step 3: 编译
对每个 .tex 文件执行：
```
xelatex -interaction=nonstopmode "{文件名}.tex"
```

检查输出中是否有 `Error`。常见错误处理：
- `Undefined color` → 检查TikZ style是否用了`#1`参数化，参考pitfalls规则1
- `Illegal parameter number` → 同上，Beamer+TikZ的`#`冲突
- `Undefined control sequence \text` → 缺少 `\usepackage{amsmath}`
- `fragile` 相关 → lstlisting在Beamer中需要`[fragile]`

### Step 4: 打开预览
```
Start-Process "{文件名}.pdf"
```

## TikZ 可视化规范

横版和解释版中使用TikZ图表。常用模式：

### 流程图
```latex
\begin{tikzpicture}
  \tikzset{sbox/.style={rectangle, rounded corners=6pt,
    minimum width=28mm, minimum height=18mm, align=center, font=\small}}
  \node[sbox, draw=blue!70, fill=blue!7] (s1) at (0,0) {...};
  \node[sbox, draw=orange!70, fill=orange!7] (s2) at (3.5,0) {...};
  \draw[-{Stealth[length=4pt]},blue!70,line width=1.5pt] (s1) -- (s2);
\end{tikzpicture}
```

### 对比图（红叉 vs 绿勾）
```latex
\node[font=\bfseries\color{red!70!black}] at (-5,2) {\faTimesCircle\; 错误做法};
\node[rectangle, draw=red!40, fill=red!5, ...] at (-5,0) {...};
\node[font=\bfseries\color{green!60!black}] at (5,2) {\faCheckCircle\; 正确做法};
\node[rectangle, draw=green!40, fill=green!5, ...] at (5,0) {...};
```

### 三栏对比
每个方框直接写 `draw=颜色, fill=颜色!5`，不用style参数化。

## 术语解释框规范（解释版专用）

```latex
\begin{termbox}{什么是 XXX？}
用一句大白话说明白。\\[2pt]
类比：像生活中的什么东西。\\[2pt]
\textbf{汇报时你可以说}：「...」
\end{termbox}
```

必须解释的术语类型：
- 英文缩写（RAG、OCR、BM25、RRF、API等）
- 技术名词（向量化、分块、检索、embedding等）
- 工具名称（Chroma、jieba、BGE-m3等）
- 行业术语（MTEB、cosine similarity等）

## 输出检查清单
- [ ] 三个 .tex 文件均已创建
- [ ] 三个 .pdf 文件均已编译成功（零Error）
- [ ] 竖版：A4竖版，传统报告格式
- [ ] 横版：16:9比例，每页一个主题，有TikZ图表
- [ ] 解释版：A4横版，每个术语有蓝色解释框，有汇报话术
