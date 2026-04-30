# xpdf LaTeX 避坑指南

## 1. Beamer 中不能用 `#` 参数化的 TikZ style
Beamer 的 frame 会吃掉 `#1`。解决方法：把 style 定义在 preamble 中，或用 `\tikzset` 定义不含 `#` 的样式，每个节点直接写 `draw=blue!70, fill=blue!7`。

## 2. `fill=white!15` 不是 15% 透明白色
xcolor 中 `white!15` = 15%白+85%黑 = 深灰色。要做半透明背景，用 `\fill[white,opacity=0.15]` + 独立 `\node` 分离文字。

## 3. Beamer + lstlisting 必须加 `[fragile]`
在 Beamer 的 `\begin{frame}` 中使用 `\begin{lstlisting}` 时，frame 必须加 `[fragile]` 选项。否则用 `{\ttfamily\scriptsize ...}` 替代。

## 4. 中文字体
XeLaTeX + ctex 默认可用字体：SimSun（宋体）、SimHei（黑体）、KaiTi（楷体）、FangSong（仿宋）。不要用 Microsoft YaHei 做正文（License问题）。

## 5. tcolorbox 的 title 参数
`\newtcolorbox{termbox}[1]{title={#1},...}` 中的 `#1` 在 article 类中没问题，但在 Beamer 的 frame 中会冲突。解释版用 article+landscape，不要用 Beamer。

## 6. fontawesome5 图标
常用图标：`\faFileCode` `\faBroom` `\faCut` `\faProjectDiagram` `\faDatabase` `\faSearch` `\faComments` `\faUser` `\faCheckCircle` `\faTimesCircle` `\faStar` `\faArrowCircleRight` `\faFlask` `\faMagic` `\faGitlab` `\faCodeBranch` `\faPython` `\faClock` `\faLayerGroup` `\faRobot`
