# TikZ 排版避坑指南 (TikZ Pitfalls)

当你使用 `tikzpicture[remember picture,overlay]` 作为底层来进行信息图布局时，请必须在生成代码前对照以下规则：

## 1. 绝对不要嵌套 `tikzpicture`
LaTeX 和 TikZ 在处理 `tikzpicture` 嵌套时，会将子层的部分配置或文字信息诡异地消除（例如渲染成一堆空白方框）。

**❌ 错误代码（嵌套）：**
```latex
\node at (0,0) {
  \begin{tikzpicture}
    \node[fill=red] {嵌套节点};
  \end{tikzpicture}
};
```
**✅ 正确做法（扁平化并利用绝对偏移）：**
将所有元素放在**同一个，也是最外层的**那一个 `tikzpicture` 下。如果需要局部整体偏移，请使用 `scope` 及 `shift`。
```latex
\begin{scope}[shift={(3cm, 2cm)}]
  \node[fill=red] at (0,0) {非嵌套节点};
\end{scope}
```
或直接在节点的坐标上基于锚点计算：`\node at ([xshift=2cm]current page.center)`

## 2. 带有小数点的循环节点命名
使用 `\foreach` 生成由参数动态命名的节点时，如果循环变量带有小数点（例如 `\x=1.5`），将会产生致命错误 `Package pgf Error: No shape named 'c1.5' is known.`，因为 TikZ 把小数点 `.5` 视作了形状的锚点解析符而非节点名的一部分。

**❌ 错误代码：**
```latex
\foreach \x in {1.5, 3.5} {
    \node (box\x) at (\x, 0) {Node};
    % box\x 渲染成 box1.5，之后你无法引用 (box1.5) 因为解析器会认为你在找 box1 形状的 .5 锚位
}
```
**✅ 正确做法：**
- 使用多参数 `\foreach \i/\x in {1/1.5, 2/3.5}`。变量 `\i` 做为节点标识 `(box\i)`，变量 `\x` 作为实际坐标使用。
- 或者直接手动铺开铺满节点：`\node (boxA) at (1.5,0); \node (boxB) at (3.5,0);`

## 3. FontAwesome5 在 foreach 中的诡异展开
FontAwesome5 的实体图标由于带有复杂的内部解析（特别是对于 xelatex 来说），有时候写进 `\foreach \i/\icon` 会导致宏无法正确展开报错。
尽量**不要把带 `\faXYZ` 的图标当成 `\foreach` 的参数**反复传入节点里，建议使用暴力展开（即多写几行显式的 `\node` 语句）。

## 4. Xcolor 与 TikZ 参数宏混用
在 `\tikzset` 中如果需要根据参数传递颜色等级：
**❌ 错误代码：**
`box/.style={fill=#1!50!white}` （当 `#1` 传入 `red!80` 时，变成了 `red!80!50!white` 会崩掉解释器）
**✅ 正确做法：**
仅针对最基础的颜色标识（`primary`，`accent` 等不带有透明度标记的原名）来进行变量插值。

## 5. 对大段文本的字号统一
节点里的文本经常会涉及到换行 `\\`。如果希望整段字体统一，请确保将具体的 `\sffamily\small` 之类的命令括在大括号内：
```latex
{\sffamily\large 第一行文字\\ 第二行文字}
```
如果不扩，或者直接使用文字选项，则只会部分生效。最好开启 `text width` 并指定 `align=center` 来实现盒子内的自动折行。
