# Page Types

Use these reference layouts when building one-page visual documents. Every example assumes the page body lives inside `\begin{tikzpicture}[remember picture,overlay] ... \end{tikzpicture}` so you can position content with page anchors.

## 0. Common Anchors

- Page center: `current page.center`
- Vertical edges: `current page.north` / `current page.south`
- Horizontal edges: `current page.west` / `current page.east`

## 1. Cover

Use this pattern for a high-drama opening page with a strong title and role cards.

```latex
% Gradient background
\shade[left color=primaryDark,right color=primaryLight]
  (current page.south west) rectangle (current page.north east);
\fill[white,opacity=0.04] ([xshift=5cm,yshift=-3cm]current page.north east) circle (10cm);
\fill[white,opacity=0.03] ([xshift=-6cm,yshift=2cm]current page.south west) circle (8cm);

% Top tag
\node[tagline=white!20,text=white!90] at ([yshift=5cm]current page.center)
  {\small\faQuoteRight\quad Program Tag / Role};

% Title block
\node[text width=16cm,align=center] at ([yshift=2.2cm]current page.center) {
  {\color{white}\sffamily\fontsize{48}{56}\selectfont\bfseries BIG MAIN TITLE}\\[4pt]
  {\color{white}\sffamily\fontsize{24}{30}\selectfont Subtitle / Action Plan}
};

% Divider
\draw[white,opacity=0.4,line width=0.8pt]
  ([xshift=-6cm,yshift=-0.5cm]current page.center) --
  ([xshift=6cm,yshift=-0.5cm]current page.center);

% Meta line
\node[text width=12cm,align=center] at ([yshift=-1.8cm]current page.center) {
  {\color{white}\sffamily\small \faCalendar\; 2026-04-05 \qquad \faMapMarker\; Shenzhen}
};

% Role cards
\node[rectangle,rounded corners=8pt,fill=white!15,
  minimum width=42mm,minimum height=18mm,text=white,align=center] (r1)
  at ([xshift=-5.2cm,yshift=-4.5cm]current page.center) {
  {\sffamily\bfseries\large \faUserTie\; Lead}\\[-1pt]
  {\sffamily\footnotesize Core viewpoint / Overall guide}
};
\node[rectangle,rounded corners=8pt,fill=white!10,
  minimum width=42mm,minimum height=18mm,text=white!80,align=center] (r2)
  at ([yshift=-4.5cm]current page.center) {
  {\sffamily\large \faUser\; Member A}
};
\node[rectangle,rounded corners=8pt,fill=white!10,
  minimum width=42mm,minimum height=18mm,text=white!80,align=center] (r3)
  at ([xshift=5.2cm,yshift=-4.5cm]current page.center) {
  {\sffamily\large \faUser\; Member B}
};
```

## 2. Positioning / Highlight Cards

Use this page to lock in principles early with a header bar and three centered cards.

```latex
% Header bar
\fill[primary] (current page.north west) rectangle ([yshift=-2.2cm]current page.north east);
\node[anchor=west,font=\sffamily\LARGE\bfseries\color{white}]
  at ([xshift=2cm,yshift=-1.1cm]current page.north west) {\faCompass\; Core Positioning};

% Three highlight cards
\node[card=48mm,minimum height=52mm] (cA) at ([xshift=-5.8cm,yshift=2cm]current page.center) {};
\node[bigIconCircle=primary] at ([yshift=8mm]cA.center) {\faHandshake};
\node[font=\sffamily\bfseries\large\color{gray80}] at ([yshift=-6mm]cA.center) {Learn First};
\node[font=\sffamily\small\color{gray60},text width=40mm,align=center]
  at ([yshift=-18mm]cA.center) {Understand the room before asking sharper questions.};

\node[card=48mm,minimum height=52mm] (cB) at ([yshift=2cm]current page.center) {};
\node[bigIconCircle=accent] at ([yshift=8mm]cB.center) {\faSearch};
\node[font=\sffamily\bfseries\large\color{gray80}] at ([yshift=-6mm]cB.center) {Ask Better};
\node[font=\sffamily\small\color{gray60},text width=40mm,align=center]
  at ([yshift=-18mm]cB.center) {Look for gaps, tension, and non-obvious advantages.};

\node[card=48mm,minimum height=52mm] (cC) at ([xshift=5.8cm,yshift=2cm]current page.center) {};
\node[bigIconCircle=success] at ([yshift=8mm]cC.center) {\faCamera};
\node[font=\sffamily\bfseries\large\color{gray80}] at ([yshift=-6mm]cC.center) {Capture Fast};
\node[font=\sffamily\small\color{gray60},text width=40mm,align=center]
  at ([yshift=-18mm]cC.center) {Save notes, photos, and quotes while they are fresh.};

% Warning strip
\node[rectangle,rounded corners=6pt,fill=dangerLight!10,draw=dangerLight!40,
  line width=0.6pt,minimum width=160mm,minimum height=14mm,
  font=\sffamily\bfseries\color{danger},align=center]
  at ([yshift=-5cm]current page.center) {
  \faExclamationTriangle\; Hard rule: no pitching, no pricing talk, no premature promises
};
```

## 3. Comparison

Use this format for DO / DON'T pages with clear one-to-one contrast.

```latex
% Column headers
\node[rectangle,rounded corners=6pt,fill=danger!8,draw=danger!80,
  minimum width=10cm,minimum height=1.6cm] (hdrNo)
  at ([xshift=-6cm,yshift=4cm]current page.center) {
  {\sffamily\bfseries\large\color{danger}\faTimesCircle\; DON'T}
};
\node[rectangle,rounded corners=6pt,fill=success!8,draw=success!80,
  minimum width=10cm,minimum height=1.6cm] (hdrYes)
  at ([xshift=6cm,yshift=4cm]current page.center) {
  {\sffamily\bfseries\large\color{success}\faCheckCircle\; DO}
};

% Row 1
\node[dobox=danger] (no1) at ([xshift=-6cm,yshift=2cm]current page.center)
  {\faTimesCircle \quad Open by criticizing the other side's product logic};
\node[dobox=success] (do1) at ([xshift=6cm,yshift=2cm]current page.center)
  {\faCheckCircle \quad Open with sincere praise, then ask about pain points};
\draw[-{Stealth[length=4pt]},gray30,line width=1pt] (no1) -- (do1);

% Row 2
\node[dobox=danger] (no2) at ([xshift=-6cm,yshift=0.5cm]current page.center)
  {\faTimesCircle \quad Reveal trade secrets or internal numbers too early};
\node[dobox=success] (do2) at ([xshift=6cm,yshift=0.5cm]current page.center)
  {\faCheckCircle \quad Frame questions as market learning and gather signal first};
\draw[-{Stealth[length=4pt]},gray30,line width=1pt] (no2) -- (do2);
```
