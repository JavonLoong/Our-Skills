# 高阶可视化元素 (Visual Elements)

当普通的列表已经无法满足用户表达高度结构化知识诉求时，使用下列基于 TikZ 的组件，极大提升页面的“PPT/信息图”属性。所有的坐标依旧以 `[yshift=, xshift=]current page.center` 形式为零点参考铺设。

## 1. 结构树图 / 层级下钻推导 (Hierarchy Vertical/Horizontal Tree)
用于展示产品拆解、思路分叉、组织架构。

```latex
% 横向展开树结构
\begin{scope}[shift={([xshift=-7cm,yshift=2cm]current page.center)}]
  % 根节点
  \node[rectangle,rounded corners=4pt,draw=primaryDark!50,fill=primaryDark,text=white,
    minimum height=1cm,align=center,font=\sffamily\bfseries\large,
    blur shadow={shadow blur steps=4,shadow opacity=10}] (root) at (0,0) {核心元模块};
    
  % 第二层节点
  \node[rectangle,rounded corners=4pt,draw=primary!50,fill=primary,text=white,
    minimum height=0.8cm,align=center,font=\sffamily] (c1) at (5,3) {产品功能设计};
  \node[rectangle,rounded corners=4pt,draw=accent!50,fill=accent,text=white,
    minimum height=0.8cm,align=center,font=\sffamily] (c2) at (5,0) {市场定价策略};
  \node[rectangle,rounded corners=4pt,draw=success!50,fill=success,text=white,
    minimum height=0.8cm,align=center,font=\sffamily] (c3) at (5,-3) {终端交付体验};
  
  % 连线 (贝塞尔样式的平滑曲线让呈现更柔和)
  \draw[out=0,in=180,primary!50,thick,->] (root.east) to (c1.west);
  \draw[out=0,in=180,accent!50,thick,->] (root.east) to (c2.west);
  \draw[out=0,in=180,success!50,thick,->] (root.east) to (c3.west);

  % 第三层展演 (只拿c1做示范)
  \node[rectangle,rounded corners=3pt,fill=primaryLight!20,draw=primaryLight!50,font=\sffamily\small] (c11) at (10, 4) {硬件指标选型};
  \node[rectangle,rounded corners=3pt,fill=primaryLight!20,draw=primaryLight!50,font=\sffamily\small] (c12) at (10, 2) {软件协同交互};
  \draw[out=0,in=180,primaryLight,thick,->] (c1.east) to (c11.west);
  \draw[out=0,in=180,primaryLight,thick,->] (c1.east) to (c12.west);
\end{scope}
```

## 2. 辐射矩阵图 / 核心发散脑图 (Radial Mindmap)
用于表述某个核心原则在四面八方是如何落地表现的。不用原生的 `mindmap` 而是利用连线和坐标计算更稳妥不出错。

```latex
\begin{scope}[shift={(current page.center)}]
  % 核心中心词
  \node[circle, minimum size=3.5cm, fill=primary, text=white,
    font=\sffamily\Large\bfseries, align=center,
    blur shadow={shadow blur steps=5,shadow opacity=20}] (center) at (0,0) {用户\\洞察};

  % 定义辅助宏以批量生成散开的节点 (需要手工展开防出错)
  % 左上角区域
  \node[rectangle,rounded corners=4pt,fill=purple!15,draw=purple!40,
    font=\sffamily\normalsize,align=center,minimum height=1cm] (n1) at (-5, 4) {人群痛点};
  \draw[purple!40,line width=1.5pt,->] (center) -- (n1);
  \node[font=\sffamily\small\color{gray60},align=left,anchor=north] at (n1.south) {解决他们每天面临的什么难题？};

  % 右上角
  \node[rectangle,rounded corners=4pt,fill=accent!15,draw=accent!40,
    font=\sffamily\normalsize,align=center,minimum height=1cm] (n2) at (5, 4) {竞争真空};
  \draw[accent!40,line width=1.5pt,-] (center) -- (n2);
  \node[font=\sffamily\small\color{gray60},align=left,anchor=north] at (n2.south) {市面上的竞品遗漏了什么功能？};

  % 左下角
  \node[rectangle,rounded corners=4pt,fill=teal!15,draw=teal!40,
    font=\sffamily\normalsize,align=center,minimum height=1cm] (n3) at (-5, -4) {支付意愿};
  \draw[teal!40,line width=1.5pt,->] (center) -- (n3);
  
  % 右下角
  \node[rectangle,rounded corners=4pt,fill=success!15,draw=success!40,
    font=\sffamily\normalsize,align=center,minimum height=1cm] (n4) at (5, -4) {替换成本};
  \draw[success!40,line width=1.5pt,->] (center) -- (n4);
\end{scope}
```

## 3. 六边形/蜂巢型能力雷达 (Honeycomb / Hexagons)
适合说明某个系统的要素组成，无明确层级，皆同等重要。并列排布。

```latex
% 首先在开头的 \usetikzlibrary 里需要带了 shapes.geometric (已经在 preamble 提供)
\begin{scope}[shift={(current page.center)}]
  % 声明一个基础统领样式
  \tikzset{
    hex/.style={
      regular polygon, regular polygon sides=6,
      minimum size=4.5cm, inner sep=0,
      draw=white, line width=1.5pt, align=center, text=white,
      font=\sffamily\large\bfseries,
      blur shadow={shadow opacity=10}
    }
  }

  % 居中的主蜂巢
  \node[hex, fill=primaryDark] (c) at (0,0) {平台引擎};

  % 围绕主蜂巢的六个角
  \node[hex, fill=accent] (n1) at (0, 4) {数据网络};
  \node[hex, fill=success] (n2) at (3.5, 2) {客户管理};
  \node[hex, fill=teal] (n3) at (3.5, -2) {商业结算};
  \node[hex, fill=purple] (n4) at (0, -4) {供应链追踪};
  \node[hex, fill=primaryLight] (n5) at (-3.5, -2) {风控审核};
  \node[hex, fill=dangerLight] (n6) at (-3.5, 2) {多端交互};

  % 也可以加入微弱的高级连接线条在底层
  \begin{scope}[on background layer]
    \draw[gray40, thick, dashed] (n1.center)--(n2.center)--(n3.center)--(n4.center)--(n5.center)--(n6.center)--cycle;
  \end{scope}
\end{scope}
```

## 4.垂直轨道时间线 (Vertical Track Timeline)
常用于流程规范时间流等。

```latex
\begin{scope}[shift={([xshift=-5cm,yshift=4cm]current page.center)}]
  % 一条背景灰色粗线做轨道基底
  \draw[gray20, line width=4pt] (0,0) -- (0, -10);

  % 节点 1 
  \node[circle, fill=primary, minimum size=6mm, draw=bgPage, line width=2pt] (t1) at (0, 0) {};
  \node[anchor=east, font=\sffamily\bfseries\large\color{primary}] at ([xshift=-0.5cm]t1.west) {00:00 - 05:00};
  \node[anchor=west, rectangle, fill=white, draw=gray20, rounded corners=4pt, text width=9cm] 
    at ([xshift=1cm]t1.east) {
    {\sffamily\bfseries 项目筹备发车阶段}\\[1mm]
    {\sffamily\small\color{gray60} 集合人员，盘点所需物资，检查系统稳定性。}
  };

  % 节点 2
  \node[circle, fill=accent, minimum size=6mm, draw=bgPage, line width=2pt] (t2) at (0, -3) {};
  \node[anchor=east, font=\sffamily\bfseries\large\color{accent}] at ([xshift=-0.5cm]t2.west) {05:00 - 15:00};
  \node[anchor=west, rectangle, fill=white, draw=gray20, rounded corners=4pt, text width=9cm] 
    at ([xshift=1cm]t2.east) {
    {\sffamily\bfseries 客服咨询接管与订单暴涨期}\\[1mm]
    {\sffamily\small\color{gray60} 系统并发挑战，保证防雪崩网关正常拦截，提供缓冲池功能。}
  };

  % 节点 3 （以此往下排解）
  \node[circle, fill=success, minimum size=6mm, draw=bgPage, line width=2pt] (t3) at (0, -7) {};
\end{scope}
```
