---
name: rough-render
description: 将 Markdown 文档转换为简洁的灰度 LaTeX PDF 文档（粗渲染版）。专注于数学公式渲染和基础可视化，使用极简灰度色系提升可读性，适合快速生成和打印。
---

# 粗渲染文件（Markdown → LaTeX → 灰度 PDF）

## 概述

将任意 Markdown 文档转换为简洁的 LaTeX 文档并编译为 PDF。核心特点：
- **灰度输出**（3色极简灰度系统，打印友好，比纯黑白更易读）
- **数学公式完美支持**（amsmath + math mode）
- **基础 TikZ 图形**（灰度填充，无阴影，保持清晰）
- **简洁表格**（booktabs 三线表 + 表头灰底 + 交替行色）
- **轻量提示框**（1种 tcolorbox，替代粗糙的 fbox）
- **中文支持**（XeLaTeX + ctex）
- **极简封面**（纯色背景 + 装饰圆形）

## 自动触发规则

当用户需要**快速生成文档**或**打印友好版本**时，自动调用本 Skill。流程为：
1. 先将内容写为 Markdown artifact
2. 按照本 Skill 的标准流程将 Markdown 渲染为 LaTeX → PDF
3. PDF 输出到与精渲染同级的目录

## 前置条件

- 系统已安装 TeX Live 或 MiKTeX（需含 XeLaTeX）
- 已安装中文字体：SimSun、SimHei、KaiTi、FangSong（Windows 默认自带）

## 工作流程

### 步骤 1：分析源文档

读取用户指定的 Markdown 文档，识别以下元素：

1. **元信息**：标题、副标题、日期、版本、作者/团队信息
2. **章节结构**：`#` → `\section`，`##` → `\subsection`，`###` → `\subsubsection`
3. **需要替换的图表**：扫描所有代码块和纯文本 ASCII 图，记录每个图的位置、用途和内容
4. **表格**：Markdown 表格 `| col1 | col2 |`
5. **引用块**：`>` 开头的引用
6. **列表**：有序和无序列表
7. **强调文本**：`**加粗**` → `\textbf{}`
8. **数学表达式**：如 `y=x²` → `$y=x^2$`，`k≠0` → `$k \neq 0$`（必须用 math mode）
9. **特殊字符**：扫描全文中的 `%`、`&`、`#`、`_`、`$`、`~`、`^` 等 LaTeX 特殊字符

### 步骤 2：创建 LaTeX 文档

在源文档的同目录下创建 `.tex` 文件。**如果文档较长（>300行 LaTeX），仍以本地 `.tex` 文件为唯一真实来源**：先搭好完整骨架，再按章节分批补全内容；每完成一段就继续本地编译验证。

#### 2.1 Preamble 模板（极简版）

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
\fancyhead[L]{\small\leftmark}
\fancyhead[R]{\small<文档短标题>}
\fancyfoot[C]{\small\thepage}
\renewcommand{\headrulewidth}{0.4pt}

% --- 数学支持 ---
\usepackage{amsmath,amssymb,amsthm}

% --- 灰度色系（3色，打印友好） ---
\usepackage[dvipsnames]{xcolor}
\definecolor{seccolor}{HTML}{333333}    % 标题色（深灰，比纯黑柔和）
\definecolor{rowalt}{HTML}{F5F5F5}      % 表格交替行（极淡灰）
\definecolor{headbg}{HTML}{EBEBEB}      % 表头背景（浅灰）
\definecolor{boxbg}{HTML}{F0F0F0}       % 提示框背景

% --- 表格 ---
\usepackage{array,booktabs,tabularx,colortbl}
\newcolumntype{Y}{>{\raggedright\arraybackslash}X}
\renewcommand{\arraystretch}{1.3}

% --- TikZ（简化版，灰度填充） ---
\usepackage{tikz}
\usetikzlibrary{arrows.meta,positioning,calc}

% --- 轻量提示框（仅1种，替代 fbox） ---
\usepackage[most]{tcolorbox}
\newtcolorbox{notebox}[1][]{enhanced,colback=boxbg,colframe=black!30,
  boxrule=0pt,leftrule=3pt,sharp corners,top=4pt,bottom=4pt,
  left=10pt,right=10pt,fonttitle=\bfseries\sffamily,title={#1}}

% --- 其他包 ---
\usepackage{enumitem}
\usepackage{hyperref}\hypersetup{colorlinks=false,pdfborder={0 0 0}}

% --- 标题样式（灰度） ---
\ctexset{
  section/format=\Large\bfseries\sffamily\color{seccolor},
  section/beforeskip=20pt,section/afterskip=10pt,
  subsection/format=\large\bfseries\sffamily\color{seccolor},
  subsection/beforeskip=12pt,subsection/afterskip=6pt,
}
```

#### 2.2 极简封面设计

使用 TikZ 绘制单色封面，包含：
- 纯色背景
- 右上角装饰性半透明大圆（增加设计感）
- 居中标题块（副标题 + 主标题 + 描述）
- 分隔线
- 底部元信息（版本、日期、团队）

```latex
\newcommand{\makecover}{%
\thispagestyle{empty}
\begin{tikzpicture}[remember picture,overlay]
  \fill[black!90](current page.south west)rectangle(current page.north east);
  \foreach \i in {1,...,6}{
    \draw[white,opacity=0.03,line width=1.5pt]
      ([yshift=-\i*3.5cm]current page.north west)--
      ([yshift=-\i*3.5cm]current page.north east);}
  \fill[white,opacity=0.04]
    ([xshift=3cm,yshift=-2cm]current page.north east)circle(8cm);
  \node[text width=14cm,align=center]
    at([yshift=3.5cm]current page.center){
    {\color{white!80}\sffamily\large <副标题>}\\[12pt]
    {\color{white}\sffamily\fontsize{36}{42}\selectfont\bfseries <主标题>}\\[8pt]
    {\color{white}\sffamily\fontsize{20}{26}\selectfont <文档类型>}\\[16pt]
    {\color{white!70}\sffamily\normalsize <一句话描述>}};
  \draw[white,opacity=0.4,line width=0.6pt]
    ([yshift=-0.5cm]current page.center)+(-5,0)--+(5,0);
  \node[text width=12cm,align=center]
    at([yshift=-2.5cm]current page.center){
    {\color{white!90}\sffamily\small <版本> \quad|\quad <日期>}\\[10pt]
    {\color{white!60}\sffamily\small <团队成员信息>}};
\end{tikzpicture}\clearpage}
```

#### 2.3 图表转换规则（灰度版）

扫描到的每种 ASCII 图应按以下方式转换为 TikZ（灰度版本）：

| ASCII 图类型 | TikZ 实现方式（黑白） |
|-------------|---------------------|
| **层级/树形结构** | 垂直排列的矩形节点 + 黑色箭头，用线型粗细区分层级 |
| **流程图** | 水平或垂直节点链 + 实线箭头连接 |
| **双栏/并列结构** | 并排放置的矩形框，用虚线分隔 |
| **递进/分层卡片** | 垂直排列的矩形，用箭头表示递进 |
| **循环/闭环** | 圆形排列的节点 + 曲线箭头形成环路 |
| **决策/判断** | 菱形判断节点 + 分支箭头 |
| **网络/图谱** | 自由布局的节点 + 有向箭头 |
| **时间线/里程碑** | 水平线 + 垂直标记点 + 描述框 |

**TikZ 灰度样式规范：**
- 所有节点使用 `rectangle` 或 `rounded corners=3pt`
- **允许灰度填充**（`fill=black!5` 浅灰底），**无阴影**
- 线条粗细区分层级：`thick`（主要）、`thin`（次要）、`dashed`（虚线）
- 字体统一使用 `\sffamily`
- 箭头使用 `Stealth[length=4pt]` 或 `->`

**实际验证过的灰度 TikZ 示例：**

层级递进图（灰度填充 + 线宽区分）：
```latex
\begin{tikzpicture}[node distance=0.6cm,every node/.style={font=\sffamily\small},
  hbox/.style={rectangle,rounded corners=3pt,minimum width=10cm,minimum height=0.75cm,draw=black}]
\node[hbox,thick,fill=black!5](n1){第一层};
\node[hbox,draw=gray,thin,fill=black!3,below=of n1](n2){第二层};
\node[hbox,draw=gray!50,very thin,fill=black!1,below=of n2](n3){第三层};
\foreach\a/\b in{n1/n2,n2/n3}{\draw[-{Stealth[length=4pt]},thick](\a)--(\b);}
\end{tikzpicture}
```

水平流程图（带灰底）：
```latex
\begin{tikzpicture}[every node/.style={font=\sffamily\small},>=Stealth,
  snode/.style={rectangle,rounded corners=4pt,minimum height=0.8cm,draw=black,thick,fill=black!4}]
\node[snode,minimum width=2.2cm](s1){步骤一};
\node[snode,minimum width=2.8cm,right=0.8cm of s1](s2){步骤二};
\node[snode,minimum width=2.8cm,right=0.8cm of s2,dashed,fill=black!2](s3){完成};
\draw[->,thick](s1)--(s2);
\draw[->,dashed](s2)--(s3);
\end{tikzpicture}
```

#### 2.4 表格转换规则（三线表 + 灰度装饰）

Markdown 表格转换为 LaTeX 表格时使用三线表 + 灰度装饰：

```latex
\begin{center}\small
\begin{tabularx}{\textwidth}{>{\bfseries}l Y Y}  % 列数和格式视内容调整
\toprule
\rowcolor{headbg}\textbf{表头1} & \textbf{表头2} & \textbf{表头3} \\
\midrule
内容1 & 内容2 & 内容3 \\
\rowcolor{rowalt}内容4 & 内容5 & 内容6 \\
内容7 & 内容8 & 内容9 \\
\rowcolor{rowalt}内容10 & 内容11 & 内容12 \\
\bottomrule
\end{tabularx}
\end{center}
```

规则：
- 使用 `booktabs` 三线表（`\toprule`、`\midrule`、`\bottomrule`）
- **表头行**使用 `\rowcolor{headbg}`（浅灰底，区分表头与内容）
- **数据行**从第2行起交替使用 `\rowcolor{rowalt}`（极淡灰，提升可读性）
- 第一列如果是标签/名称，使用 `>{\bfseries}` 加粗
- 自适应列宽使用 `Y` 类型
- 固定宽度列使用 `l` 或 `c`

#### 2.5 其他元素转换

| Markdown | LaTeX（黑白版） |
|----------|----------------|
| `> 引用文本` | `\begin{notebox} ... \end{notebox}` |
| `> **重要结论**` | `\begin{notebox}[结论标题] ... \end{notebox}` |
| `- 列表项` | `\begin{itemize}[leftmargin=2em] \item ... \end{itemize}` |
| `1. 有序列表` | `\begin{enumerate}[leftmargin=2em] \item ... \end{enumerate}` |
| `**加粗**` | `\textbf{...}` |
| `---` 分隔线 | `\clearpage` 或 `\bigskip\hrule\bigskip` |
| `50%` | `50\%`（必须转义百分号） |
| `y=x²` | `$y=x^2$`（数学表达式必须用 math mode） |
| `→` 在正文中 | `$\rightarrow$` |
| `≤5分钟` | `$\leq$5分钟` |
| ✅ / ❌ / ⚠️ | `\checkmark` / `$\times$` / `!`（简单字符替代） |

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

%%% ===== preamble（使用灰度色系，与单体模式完全相同）=====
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
5. 可以使用 main.tex preamble 中定义的所有宏、颜色、环境（`notebox`、`\bibref` 等）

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

---

### 步骤 3：编译 PDF

在源文件目录下执行编译（编译两次以生成正确的目录和交叉引用）：

```powershell
# 第一遍编译
xelatex -interaction=nonstopmode <filename>.tex
```

检查 exit code。如果为 0，直接进行第二遍：

```powershell
# 第二遍编译（生成正确的 TOC 页码）
xelatex -interaction=nonstopmode <filename>.tex
```

如果 exit code 非 0，检查输出中的 `! ...` 错误行，修复后重新编译。

### 步骤 4：验证 PDF

确认 PDF 已成功生成：

```powershell
Get-Item <filename>.pdf | Format-List Name, Length, LastWriteTime
```

如需人工目检，可再执行 `Start-Process <filename>.pdf` 打开预览；这一步是可选的。

### 步骤 5：清理临时文件（仅保留 .tex 和 .pdf）

删除编译过程中产生的常见辅助文件，最终目录中通常保留 `.tex` 和 `.pdf`：

```powershell
Remove-Item <filename>.aux, <filename>.log, <filename>.out, <filename>.toc, <filename>.fls, <filename>.fdb_latexmk, <filename>.synctex.gz, <filename>.nav, <filename>.snm, <filename>.vrb, <filename>.bbl, <filename>.blg, <filename>.xdv -Force -ErrorAction SilentlyContinue
```

## 质量检查清单

编译完成后确认以下要点：

- [ ] 封面页渲染正常（单色背景 + 装饰圆 + 标题居中）
- [ ] 目录页页码正确（需两遍编译）
- [ ] 所有 ASCII 图已替换为 TikZ 图形，保持清晰可读
- [ ] 表格使用三线表格式 + 表头灰底 + 交替行色，无溢出页面
- [ ] 中文字体渲染正常（无方块字/缺字）
- [ ] 页眉页脚显示正确
- [ ] 无编译错误（exit code = 0）
- [ ] 数学表达式全部在 math mode 中
- [ ] 百分号 `%` 已全部转义为 `\%`
- [ ] 文档为灰度输出（仅使用预定义灰度色系，无彩色元素）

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

### Q: 数学公式显示异常
A: 确保所有数学符号都在 math mode 中：`$...$` 或 `\(...\)`。特别注意 `²` → `^2`、`³` → `^3`、`≠` → `\neq`、`≤` → `\leq`、`≥` → `\geq`。

### Q: 想要升级为彩色版本
A: 粗渲染已内置 `xcolor`。如需进一步升级为全彩色版本，请改用精渲染 Skill（`fine-render`），它包含完整的 10 色体系、4 种 tcolorbox、blur shadow 等。
