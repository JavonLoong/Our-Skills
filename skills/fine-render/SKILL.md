---
name: fine-render
description: 将 Markdown 文档转换为精美的彩色 LaTeX PDF 文档（精渲染版）。自动识别文档中的 ASCII 图表并替换为 TikZ 矢量图形，生成包含专业封面、目录、交替配色表格、彩色标题层级的高质量 PDF。适合正式展示和电子阅读。
---

# 精渲染文件（Markdown → LaTeX → 彩色 PDF）

## 概述

将任意 Markdown 文档转换为精美的**彩色** LaTeX 文档并编译为 PDF（精渲染版，区别于粗渲染的黑白简约版）。核心能力包括：
- 自动生成专业封面页（双色渐变背景 + 装饰线条/圆形）
- ASCII/代码块图表自动识别并替换为 TikZ 矢量图形（blur shadow + 圆角 + 颜色体系）
- 表格优化（booktabs 三线表 + 交替行颜色 + 彩色表头 + tabularx 自适应列宽）
- 多种 tcolorbox 提示框（keypoint / quotebox / warningbox / reportbox）
- 中文完美支持（XeLaTeX + ctex + 中文章节编号）
- 自动生成目录
- 行距优化（setspace 1.2倍行距）

## 自动触发规则

当用户要求**细致地解释论文中的某些内容**（如定理、命题、证明思路等）时，解释完成后**必须**自动调用本 Skill 将分析内容渲染为 PDF。流程为：
1. 先将解释内容写为 Markdown artifact
2. 按照本 Skill 的标准流程将 Markdown 渲染为 LaTeX → PDF
3. PDF 输出到论文所在的同级目录或参考论文目录

## 前置条件

- 系统已安装 TeX Live 或 MiKTeX（需含 XeLaTeX）
- 已安装中文字体：SimSun、SimHei、KaiTi、FangSong（Windows 默认自带）

## 工作流程

### 步骤 1：分析源文档

读取用户指定的 Markdown 文档，识别以下元素：

1. **元信息**：标题、副标题、日期、版本、作者/团队信息
2. **章节结构**：`#` → `\section`，`##` → `\subsection`，`###` → `\subsubsection`
3. **需要替换的图表**：扫描所有代码块和纯文本 ASCII 图（箭头 `→`、`↓`、框线 `┌──┐`、树形 `├──`），记录每个图的位置、用途和内容
4. **表格**：Markdown 表格 `| col1 | col2 |`
5. **引用块**：`>` 开头的引用
6. **列表**：有序和无序列表
7. **强调文本**：`**加粗**` → `\textbf{}`
8. **特殊提示框**：如需要高亮的关键结论
9. **特殊字符**：扫描全文中的 `%`、`&`、`#`、`_`、`$`、`~`、`^` 等 LaTeX 特殊字符，记录需要转义的位置（如 `50%` → `50\%`）
10. **数学表达式**：如 `y=x²` → `$y=x^2$`，`k≠0` → `$k \neq 0$`

### 步骤 2：创建 LaTeX 文档

在源文档的同目录下创建 `.tex` 文件。**如果文档较长（>200行 LaTeX），仍以本地 `.tex` 文件为唯一真实来源**：先搭好完整骨架，再按章节分批补全文本或 TikZ 代码；每完成一段就继续在同一个文件上本地编译验证，不依赖旧的分段写入工具。

#### 2.1 Preamble 模板

```latex
% !TEX program = xelatex
\documentclass[11pt,a4paper]{article}

% --- 中文支持 ---
\usepackage[UTF8,heading=true]{ctex}
\setCJKmainfont{SimSun}[BoldFont=SimHei,ItalicFont=KaiTi]
\setCJKsansfont{SimHei}
\setCJKmonofont{FangSong}

% --- 页面布局 ---
\usepackage[top=25mm,bottom=25mm,left=20mm,right=20mm]{geometry}
\usepackage{fancyhdr}\pagestyle{fancy}\fancyhf{}
\fancyhead[L]{\small\color{gray60}\leftmark}
\fancyhead[R]{\small\color{gray60}<文档短标题>}
\fancyfoot[C]{\small\color{gray60}\thepage}
\renewcommand{\headrulewidth}{0.4pt}

% --- 颜色系统（10色） ---
\usepackage[dvipsnames,svgnames,x11names]{xcolor}
\definecolor{primary}{HTML}{1A73E8}
\definecolor{accent}{HTML}{E8710A}
\definecolor{success}{HTML}{0D904F}
\definecolor{danger}{HTML}{D93025}
\definecolor{bglight}{HTML}{F8F9FA}
\definecolor{bgblue}{HTML}{E8F0FE}
\definecolor{gray60}{HTML}{666666}
\definecolor{gray30}{HTML}{B0B0B0}
\definecolor{coverdark}{HTML}{0D47A1}   % 封面深色
\definecolor{coverlight}{HTML}{1976D2}  % 封面浅色

% --- 表格 ---
\usepackage{array,booktabs,tabularx,colortbl}
\newcolumntype{Y}{>{\raggedright\arraybackslash}X}
\renewcommand{\arraystretch}{1.35}

% --- TikZ（只加载实际需要的库） ---
\usepackage{tikz}
\usetikzlibrary{arrows.meta,positioning,shadows.blur,calc}

% --- 其他包 ---
\usepackage{enumitem,fontawesome5,pifont}
\usepackage[most]{tcolorbox}
\usepackage{hyperref}\hypersetup{colorlinks=true,linkcolor=primary,urlcolor=primary}
\usepackage{setspace}\setstretch{1.2}

% --- 标题样式（含中文编号） ---
\ctexset{
  section/format=\Large\bfseries\sffamily\color{primary},
  section/beforeskip=20pt,section/afterskip=10pt,
  section/name={,、},section/number=\chinese{section},
  subsection/format=\large\bfseries\sffamily\color{primary!80!black},
  subsection/beforeskip=12pt,subsection/afterskip=6pt,
}
\renewcommand{\thesubsection}{\arabic{section}.\arabic{subsection}}

% --- tcolorbox 样式（4种） ---
\newtcolorbox{keypoint}[1][]{enhanced,colback=bgblue,colframe=primary,
  boxrule=0pt,leftrule=4pt,fonttitle=\bfseries\sffamily\color{primary},
  title={#1},sharp corners,top=6pt,bottom=6pt,left=10pt,right=10pt,
  shadow={1mm}{-1mm}{0mm}{black!15}}
\newtcolorbox{warningbox}[1][]{enhanced,colback=red!3,colframe=danger,
  boxrule=0pt,leftrule=4pt,fonttitle=\bfseries\sffamily\color{danger},
  title={#1},sharp corners,top=6pt,bottom=6pt,left=10pt,right=10pt}
\newtcolorbox{quotebox}{enhanced,colback=bglight,colframe=gray30,
  boxrule=0pt,leftrule=3pt,sharp corners,top=4pt,bottom=4pt,left=10pt,right=10pt,
  fontupper=\itshape}
\newtcolorbox{reportbox}[1][]{enhanced,colback=bglight,colframe=primary!40,
  boxrule=0.6pt,fonttitle=\bfseries\sffamily\small\color{primary},
  title={#1},rounded corners,top=6pt,bottom=6pt,left=10pt,right=10pt}
```

> **注意**：`section/name={,、}` + `section/number=\chinese{section}` 实现中文章节编号（一、二、三…）。如果文档使用阿拉伯数字编号，删除这两行即可。
> `\renewcommand{\thesubsection}{\arabic{section}.\arabic{subsection}}` 确保 subsection 始终为 `1.1` 格式。

#### 2.2 封面设计

使用 TikZ 绘制全页封面，包含：
- 双色渐变背景（`left color=coverdark, right color=coverlight`）
- 8条装饰性白色半透明水平线
- 右上角装饰性半透明大圆
- 居中标题块（副标题 + 主标题 + 描述，白色字体 + 透明度分级）
- 白色分隔线
- 底部元信息（版本、日期、团队）

```latex
\newcommand{\makecover}{%
\thispagestyle{empty}
\begin{tikzpicture}[remember picture,overlay]
  \fill[left color=coverdark,right color=coverlight]
    (current page.south west)rectangle(current page.north east);
  \foreach \i in {1,...,8}{\draw[white,opacity=0.06,line width=2pt]
    ([yshift=-\i*3.2cm]current page.north west)--
    ([yshift=-\i*3.2cm]current page.north east);}
  \fill[white,opacity=0.04]
    ([xshift=3cm,yshift=-2cm]current page.north east)circle(8cm);
  \node[text width=14cm,align=center]
    at([yshift=3.5cm]current page.center){
    {\color{white!70}\sffamily\large <副标题>}\\[12pt]
    {\color{white}\sffamily\fontsize{36}{42}\selectfont\bfseries <主标题>}\\[8pt]
    {\color{white}\sffamily\fontsize{20}{26}\selectfont <文档类型>}\\[16pt]
    {\color{white!80}\sffamily\normalsize <一句话描述>}};
  \draw[white,opacity=0.5,line width=0.6pt]
    ([yshift=-0.5cm]current page.center)+(-5,0)--+(5,0);
  \node[text width=12cm,align=center]
    at([yshift=-2.5cm]current page.center){
    {\color{white!90}\sffamily\small <版本> \quad|\quad <日期>}\\[10pt]
    {\color{white!70}\sffamily\small <团队成员信息>}};
\end{tikzpicture}\clearpage}
```

#### 2.3 图表转换规则

扫描到的每种 ASCII 图应按以下方式转换为 TikZ：

| ASCII 图类型 | TikZ 实现方式 |
|-------------|-------------|
| **层级/树形结构**（`↓` 箭头连接多层） | 垂直排列的圆角矩形节点 + Stealth 箭头，**逐节点显式设置递减颜色**（见 §2.6 陷阱 1） |
| **流程图**（`→` 箭头串联步骤） | 水平或垂直节点链 + 带颜色的箭头连接 |
| **双栏/并列结构**（左右两部分） | 并排放置的填色矩形区域，各自包含文本 |
| **递进/分层卡片**（树形 `├──`、`└──`） | 垂直排列的不同颜色卡片（primary/accent/success/danger），箭头表示递进 |
| **循环/闭环**（A→B→C→A） | 圆形排列的节点 + `bend` 曲线箭头形成环路 |
| **决策/判断**（if-else 逻辑） | 菱形判断节点 + 分支箭头连接不同结果 |
| **网络/图谱**（节点间有依赖关系） | 自由布局的圆角节点 + 有向箭头，不同颜色表示不同类别 |
| **时间线/里程碑** | 水平线 + 垂直标记点 + 上下交替的描述框 |

**TikZ 通用样式规范：**
- 所有节点使用 `rounded corners=4pt`
- 添加 `blur shadow={shadow blur steps=3-4,shadow opacity=8-12}` 轻微阴影增加立体感
- 使用预定义颜色系统（primary/accent/success/danger）
- 字体统一使用 `\sffamily`（节点内 `font=\sffamily\small` 或 `\footnotesize`）
- 箭头使用 `Stealth[length=4-5pt]` 样式
- 节点间距使用 `node distance=0.5cm` 或 `right=0.8cm of ...`

**实际验证过的 TikZ 图示例：**

层级递进图（注意每个节点显式指定颜色）：
```latex
\begin{tikzpicture}[node distance=0.5cm,every node/.style={font=\sffamily\small},
  hbox/.style={rounded corners=4pt,minimum width=10cm,minimum height=0.75cm,
    blur shadow={shadow blur steps=4,shadow xshift=0.3mm,shadow yshift=-0.3mm,shadow opacity=12}}]
\node[hbox,draw=primary,fill=primary!10](n1){第一层};
\node[hbox,draw=primary!85,fill=primary!8,below=of n1](n2){第二层};
\node[hbox,draw=primary!70,fill=primary!7,below=of n2](n3){第三层};
\foreach\a/\b in{n1/n2,n2/n3}{\draw[-{Stealth[length=4pt]},primary!50,thick](\a)--(\b);}
\end{tikzpicture}
```

水平流程图（注意自定义 style 不能叫 `step`）：
```latex
\begin{tikzpicture}[every node/.style={font=\sffamily\small},>=Stealth,
  snode/.style={draw=primary!50,fill=primary!8,rounded corners=5pt,minimum height=0.9cm,
    blur shadow={shadow blur steps=3,shadow opacity=8}}]
\node[snode,minimum width=2.2cm](s1){步骤一};
\node[snode,minimum width=2.8cm,right=0.5cm of s1](s2){步骤二};
\node[snode,minimum width=2.8cm,right=0.5cm of s2,fill=success!8,draw=success!50](s3){完成};
\draw[->,thick,primary!50](s1)--(s2);
\draw[->,thick,success!60](s2)--(s3);
\end{tikzpicture}
```

四层递进卡片图：
```latex
\begin{tikzpicture}[every node/.style={font=\sffamily},
  layer/.style={draw=#1!50,fill=#1!6,rounded corners=5pt,minimum width=12.5cm,minimum height=1.4cm,
    blur shadow={shadow blur steps=3,shadow opacity=8}}]
\node[layer=primary](l1){};
\node[font=\sffamily\footnotesize\bfseries,text=primary,anchor=west]at([xshift=0.3cm]l1.west){第一层标题};
\node[font=\sffamily\tiny,text=gray60,anchor=east]at([xshift=-0.3cm]l1.east){描述文字};
\node[layer=accent,below=0.3cm of l1](l2){};
\node[font=\sffamily\footnotesize\bfseries,text=accent,anchor=west]at([xshift=0.3cm]l2.west){第二层标题};
\foreach\a/\b in{l1/l2}{\draw[-{Stealth[length=4pt]},gray30,thick](\a)--(\b);}
\end{tikzpicture}
```

知识图谱/依赖网络：
```latex
\begin{tikzpicture}[every node/.style={font=\sffamily\footnotesize},>=Stealth,
  kp/.style={draw=primary!50,fill=primary!8,rounded corners=4pt,minimum width=2cm,minimum height=0.65cm,
    blur shadow={shadow blur steps=3,shadow opacity=8}},
  kp2/.style={draw=accent!50,fill=accent!8,rounded corners=4pt,minimum width=2cm,minimum height=0.65cm,
    blur shadow={shadow blur steps=3,shadow opacity=8}}]
\node[kp](a){节点A};
\node[kp,right=1cm of a](b){节点B};
\node[kp2,below=0.8cm of b](c){节点C};
\draw[->,thick,primary!40](a)--(b);
\draw[->,thick,accent!40](b)--(c);
\end{tikzpicture}
```

带 FontAwesome 图标的流程图：
```latex
\begin{tikzpicture}[every node/.style={font=\sffamily\small},>=Stealth,
  box/.style={draw=#1!60,fill=#1!8,rounded corners=5pt,minimum width=3.2cm,minimum height=1cm,
    blur shadow={shadow blur steps=3,shadow opacity=10}}]
\node[box=primary](t1){\faChalkboardTeacher\; 输入端};
\node[box=accent,right=1.2cm of t1](ai){\faRobot\; AI处理};
\node[box=success,right=1.2cm of ai](t2){\faChartBar\; 输出端};
\draw[->,thick,primary!60](t1)--node[above,font=\sffamily\tiny]{数据}(ai);
\draw[->,thick,accent!60](ai)--node[above,font=\sffamily\tiny]{结果}(t2);
\end{tikzpicture}
```

#### 2.4 表格转换规则

Markdown 表格转换为 LaTeX 表格时应用以下样式：

```latex
\begin{center}\small  % 或 \footnotesize，视内容密度调整
\begin{tabularx}{\textwidth}{>{\bfseries}l Y Y}  % 列数和格式视内容调整
\toprule
\rowcolor{bgblue}\textbf{表头1} & \textbf{表头2} & \textbf{表头3} \\
\midrule
内容1 & 内容2 & 内容3 \\
\rowcolor{bglight}内容4 & 内容5 & 内容6 \\  % 交替行颜色
内容7 & 内容8 & 内容9 \\
\bottomrule
\end{tabularx}
\end{center}
```

规则：
- 表头行使用 `\rowcolor{bgblue}` 蓝色底
- 数据行交替使用 `\rowcolor{bglight}`（每隔一行，从第2行数据开始）
- 第一列如果是标签/名称，使用 `>{\bfseries}` 加粗
- 自适应列宽使用 `Y` 类型（等价于 `>{\raggedright\arraybackslash}X`）
- 固定宽度列使用 `l` 或 `c`
- 宽表格使用 `\footnotesize`，正常表格使用 `\small`
- 星级评分用 FontAwesome：`\textcolor{accent}{\faStar\faStar\faStar}\textcolor{gray30}{\faStar\faStar}` 表示 3/5 星

#### 2.5 其他元素转换

| Markdown | LaTeX |
|----------|-------|
| `> 引用文本` | `\begin{quotebox} ... \end{quotebox}` |
| `> **重要结论**` | `\begin{keypoint}[标题] ... \end{keypoint}` |
| `> ⚠️ 警告` | `\begin{warningbox}[标题] ... \end{warningbox}` |
| 示例报告/卡片 | `\begin{reportbox}[标题] ... \end{reportbox}` |
| `- 列表项` | `\begin{itemize}[leftmargin=2em] \item ... \end{itemize}` |
| `1. 有序列表` | `\begin{enumerate}[leftmargin=2em] \item ... \end{enumerate}` |
| `**加粗**` | `\textbf{...}` |
| `---` 分隔线 | `\clearpage`（大分隔）或 `\bigskip\hrule\bigskip`（小分隔） |
| `50%` | `50\%`（必须转义百分号） |
| `y=x²` | `$y=x^2$`（数学表达式用 math mode） |
| `→` 在正文中 | `$\rightarrow$` |
| `≤5分钟` | `$\leq$5分钟` |
| ✅ / ❌ / ⚠️ | `\textcolor{success}{\ding{51}}` / `\textcolor{danger}{\ding{55}}` / `\textcolor{accent}{\faExclamationTriangle}` |
| `¥` | `\textyen` 或直接 `￥`（xelatex 支持 Unicode） |

#### 2.6 ⚠️ 已验证的 TikZ 陷阱（必读）

以下是实际编译中遇到并已修复的关键问题。**每次写 TikZ 代码时必须检查**：

**陷阱 1：嵌套 xcolor 表达式中的参数替换**
```
❌ 错误：fill=primary!#1!8     → 当 #1=85 时变成 fill=primary!85!8，xcolor 将 8 解析为颜色名
❌ 错误：fill=primary!#1!white → 同理
✅ 正确：为每个节点显式指定颜色值
         \node[draw=primary,fill=primary!10] ...
         \node[draw=primary!85,fill=primary!8] ...
         \node[draw=primary!70,fill=primary!7] ...
```

**陷阱 2：TikZ style 命名冲突**
```
❌ 错误：step/.style={...}  → 'step' 是 TikZ 内置关键字，会报 "requires a value"
✅ 正确：snode/.style={...} 或 flowstep/.style={...} 等不冲突的名字
```

**陷阱 3：`box/.style` 中 `#1` 在嵌套颜色表达式的使用**
```
❌ 错误：box/.style={draw=#1!60,fill=#1!8,...}  → 当 #1=primary!40 时，fill 变成 primary!40!8
✅ 正确：如果需要 style 参数化，确保 #1 是基础色名（primary/accent/success/danger），不含 ! 后缀
         或者直接为每个节点写全 draw 和 fill 值
```

**陷阱 4：SimHei 字体 bold/italic 替代警告**
```
⚠️ 正常现象：SimHei 没有 bold/italic 变体，xelatex 会自动替代。
   "Font shape 'TU/SimHei(0)/b/n' undefined, using 'TU/SimHei(0)/m/n' instead"
   这是无害警告，不需要修复。
```

### 步骤 2.5：分体模式（可选，用于多 Agent 并发或长文档）

当源文档 **>5 个章节**或 **Markdown >300 行**时，改用分体模式，将单体 `.tex` 拆为主控文件 + 多个章节文件。

#### 何时启用

| 场景 | 是否启用 |
|------|---------|
| 短文档（<5章/<300行 Markdown） | 不启用，按原有单体 .tex 流程 |
| 长文档但单人操作 | 可选启用（降低单次 write 超时风险） |
| 长文档 + 多 Agent 并发 | **必须启用** |
| 源文档已有 `merged_parts/` 分片 | **强烈建议启用**，与 Markdown 分片一一对应 |

#### 目录结构

```text
输出目录/
├── main.tex                ← 主控文件（preamble + cover + \input 链）
├── sections/
│   ├── 01_xxx.tex          ← 章节文件 1
│   ├── 02_xxx.tex          ← 章节文件 2
│   ├── ...
│   └── NN_xxx.tex          ← 章节文件 N
└── main.pdf                ← 编译输出
```

#### 主控文件 main.tex 结构

```latex
% !TEX program = xelatex
\documentclass[11pt,a4paper]{article}

%%% ===== preamble（使用彩色 10 色体系，与单体模式完全相同）=====
%% 把步骤 2.1 的完整 preamble 放在这里
%%% ===== preamble 结束 =====

%%% ===== 封面 =====
%% 把步骤 2.2 的 \makecover 定义放在这里
%%% ===== 封面结束 =====

%%% ===== 参考文献宏（可选） =====
\newcommand{\bibref}[1]{[#1]}  % 章节文件中用 \bibref{5} 引用
%%% =====

\begin{document}
\makecover
\tableofcontents\clearpage

\input{sections/01_xxx}
\input{sections/02_xxx}
% ... 按顺序 \input 所有章节 ...
\input{sections/NN_xxx}

\end{document}
```

> **注意**：`\input{sections/01_xxx}` 路径相对于 main.tex 所在目录，**不含 `.tex` 后缀**。

#### 章节文件规则

每个 `sections/*.tex` 文件：

1. **不含** `\documentclass`、`\usepackage`、`\begin{document}` 等 preamble 内容
2. **直接从** `\section{...}` 或 `\subsection{...}` 开始
3. **开头加注释行**标明来源和负责人：
   ```latex
   % Source: merged_parts/06_linkage.md | Agent: A | Last-edit: 2026-04-15
   \section{项目构成的联动体系}
   ...
   ```
4. **不得**互相 `\input`（只有 main.tex 可以 `\input`）
5. 可以使用 main.tex preamble 中定义的所有宏、颜色、环境（`keypoint`、`warningbox`、`quotebox`、`reportbox`、`\bibref` 等）

#### 多 Agent 并发流程

```text
阶段 1：协调者创建骨架
  ├─ git pull --rebase
  ├─ 创建 main.tex（完整 preamble + \input 链）
  ├─ 创建 sections/ 目录
  ├─ 将不需要多人协作的章节直接转为 .tex 写入 sections/
  ├─ git add .; git commit -m "Auto-sync: 创建分体渲染骨架"; git push
  └─ 通知其他 agent 开始

阶段 2：多个 Agent 并行
  ├─ Agent A：git pull → 读源 .md → 写 sections/06_linkage.tex → commit; push
  ├─ Agent B：git pull → 读源 .md → 写 sections/07_bubu_vision.tex → commit; push
  ├─ Agent C：git pull → 读源 .md → 写 sections/08_embed_points.tex → commit; push
  └─ Agent D：git pull → 读源 .md → 写 sections/11_conclusion.tex → commit; push
  （每个 agent 只创建/修改自己负责的 sections/*.tex，零冲突）

阶段 3：编译者
  ├─ git pull --rebase（拉取所有章节文件）
  ├─ xelatex main.tex × 2
  ├─ 验证 PDF + 清理临时文件
  └─ git add .; commit; push
```

#### 与 merged_parts/ 的映射

如果源 Markdown 已按 `merged_parts/` 拆分，章节文件应**一一对应**：

```text
merged_parts/01_header_evidence.md  →  main.tex (封面) + sections/01_evidence.tex
merged_parts/02_procurement.md      →  sections/02_procurement.tex
merged_parts/06_linkage.md          →  sections/06_linkage.tex
...（以此类推）
```

#### 精渲染分体模式的额外注意事项

- 章节文件中可以自由使用 `keypoint`、`warningbox`、`quotebox`、`reportbox` 四种 tcolorbox
- FontAwesome 图标（`\faChalkboardTeacher`、`\faRobot` 等）在所有章节文件中可用
- TikZ 的 `blur shadow` 在章节文件中可用（已在 preamble 加载 `shadows.blur` 库）
- 仍需遵守 §2.6 的 TikZ 陷阱规则（命名冲突、嵌套 xcolor 参数化等）

---

### 步骤 3：编译 PDF（本地路径为主）

默认走本地 XeLaTeX 双遍编译；本 Skill 以"当前机器可直接生成 PDF"为主流程。

```powershell
# 第一遍编译
xelatex -interaction=nonstopmode <filename>.tex
```

检查 exit code。如果为 0 或只有 font shape 警告，直接进行第二遍：

```powershell
# 第二遍编译（生成正确的 TOC 页码）
xelatex -interaction=nonstopmode <filename>.tex
```

如果 exit code 非 0，检查输出中的 `! ...` 错误行，修复后重新编译。

#### 可选：仓库已有稳定工作流时再接入远端编译

如果仓库里**已经存在并由团队维护**的 PDF 编译 workflow，可以把本地通过的 `.tex` 交给该流程复编译；但这不是本 Skill 的主依赖，也不应阻塞本地交付。若仓库没有现成 workflow，就停留在本地编译结果即可。

### 步骤 4：验证 PDF（仅本地路径需要）

确认 PDF 已成功生成：

```powershell
Get-Item <filename>.pdf | Format-List Name, Length, LastWriteTime
```

如需人工目检，可再执行 `Start-Process <filename>.pdf` 打开预览；这一步是可选的。

### 步骤 5：清理临时文件（仅本地路径需要）

删除编译过程中产生的常见辅助文件，最终目录中通常保留 `.tex` 和 `.pdf`：

```powershell
Remove-Item <filename>.aux, <filename>.log, <filename>.out, <filename>.toc, <filename>.fls, <filename>.fdb_latexmk, <filename>.synctex.gz, <filename>.nav, <filename>.snm, <filename>.vrb, <filename>.bbl, <filename>.blg, <filename>.xdv -Force -ErrorAction SilentlyContinue
```

## 质量检查清单

编译完成后确认以下要点：

- [ ] 封面页渲染正常（双色渐变背景 + 标题居中 + 装饰元素）
- [ ] 目录页页码正确（需两遍编译）
- [ ] 所有 ASCII 图已替换为 TikZ 矢量图，没有残留的等宽字体文本框
- [ ] 表格交替配色正常，无溢出页面
- [ ] 中文字体渲染正常（无方块字/缺字）
- [ ] 页眉页脚显示正确
- [ ] 无编译错误（exit code = 0，font shape 警告可忽略）
- [ ] 百分号 `%` 已全部转义为 `\%`
- [ ] 无 TikZ style 命名冲突（未使用 `step` 等内置名）
- [ ] 无嵌套 xcolor 参数化陷阱

## 常见问题

### Q: 编译报错 "Font not found"
A: Windows 默认自带 SimSun/SimHei/KaiTi/FangSong。如果缺失，可替换为：
```latex
\setCJKmainfont{Noto Serif CJK SC}[BoldFont=Noto Sans CJK SC]
```
如果这些字体也不存在，就改成当前机器上已确认可用的中文字体组合；不要把 `Microsoft YaHei` 作为正文默认字体。

### Q: 表格超出页面宽度
A: 将 `tabularx` 的固定宽度列 `l` 改为自适应列 `Y`，或适当缩小字体（`\footnotesize`）。

### Q: TikZ 图形节点位置不理想
A: 使用 `[xshift=Xcm, yshift=Ycm]` 微调，或改用绝对坐标 `at (X,Y)`。

### Q: 中文标点出现在行首
A: ctex 包默认处理中文标点禁则，如仍有问题可添加 `\punctstyle{kaiming}`。

### Q: 文档过长导致单次生成内容过大
A: 先建立完整骨架 `.tex`，再按章节逐步补全文本、表格和 TikZ 代码；每补完一段就立即运行一次 `xelatex` 检查，不再依赖旧式多步写入工具链。

### Q: xcolor "Undefined color" 错误
A: 检查是否在 TikZ style 中使用了 `primary!#1!数字` 形式的嵌套颜色表达式。将参数化颜色改为逐节点显式指定（见 §2.6 陷阱 1）。

### Q: "The key '/tikz/step' requires a value" 错误
A: TikZ style 名字 `step` 与内置关键字冲突。改用 `snode`、`flowstep` 等名字。
