---
name: kml-route-generator
description: |
  从文字旅行计划/行程文档生成包含真实路线（非直线）的 KML 地图文件，
  并可通过 Playwright 浏览器自动化将 KML 导入 Google My Maps、设置公开分享。
  覆盖从文字行程 → KML 生成 → Google My Maps 发布的完整闭环。
  触发场景：
  (1) 用户有一份文字行程计划，想生成路线地图
  (2) 用户要求生成 KML/KMZ 文件
  (3) 用户想把行程导入 Google Maps / Google Earth
  (4) 用户提到"路线图""行程地图""导航地图"等关键词
  (5) 用户有 KML 文件想导入 Google My Maps
  (6) 用户要求生成 Google 地图分享链接
  (7) 用户说"把 KML 导入谷歌地图""帮我分享地图""上传到 My Maps"
  (8) 用户在生成 KML 后希望直接发布
  依赖：
  - google-maps MCP 服务器（用于地理编码和路线查询）
  - playwright MCP 服务器（可选，用于自动导入 Google My Maps）
---

# KML 路线图生成器

从文字旅行计划生成包含**真实路线折线**的 KML 文件，可直接导入 Google My Maps。
支持通过 Playwright 自动化将 KML 导入 Google My Maps 并生成公开分享链接（见末尾章节）。

## 前置条件检查

1. **优先检查 Google Maps MCP**：如果 session 提供 `google-maps` MCP，调用 `maps_geocode`（地址: "北京天安门"）确认返回坐标。
2. **如果 MCP 不可用**：检查 `GOOGLE_MAPS_API_KEY` 是否可从当前进程或用户级环境变量读取。
3. **如果 API Key 可用**：允许直接调用 Google Geocoding HTTP API + Routes API v2 继续完成地理编码与真实折线获取；**不要因为缺少 MCP 就阻断整个 skill**。
4. **只有当 MCP 与 HTTP API 都不可用时**：才告知用户需要安装 Google Maps MCP 或配置 API Key（启用 Geocoding API + Routes API）。

## 区域 API 策略

### 判断规则

1. **所有非直线路段的真实折线**统一通过 Google 路线能力获取：优先 `maps_directions`，MCP 不可用时可用 Google Routes HTTP API v2 直连。
2. **中国大陆路段**优先用高德 MCP 辅助地理编码、换乘信息和距离估算，但**不把高德当作折线来源**。
3. **非中国大陆路段**直接使用 Google Maps MCP（编码 + 路线）；公交/地铁/铁路优先 `transit`。

### 中国大陆：高德做“地址/换乘信息”，Google 做“折线”

> 这份 skill 的固定契约是：
> - **真实路线折线**：统一来自 Google 路线能力（`maps_directions` 或 Routes HTTP API v2）
> - **中国大陆地址命中 / 换乘方案**：优先来自高德 MCP
> - **飞机 / 轮渡 / 缆车 / API 全失败**：才允许直线降级

| 需求 | 工具 | 作用 |
|------|------|------|
| 地理编码 | 高德 `maps_geo` | 中国大陆地址命中率更高；返回 GCJ-02，写 KML 前必须转 WGS-84 |
| 公交/地铁/高铁换乘信息 | 高德 `maps_transit` | 读取站名、换乘方式、时长、票价等说明信息 |
| 距离估算 | 高德 `maps_distance` | 辅助推断交通方式（可选） |
| 步行折线 | Google `maps_directions` + `walking` | 获取真实步行路径 |
| 驾车/打车/大陆 transit 近似折线 | Google `maps_directions` + `driving` | 获取可写入 KML 的真实道路折线 |
| 骑行折线 | Google `maps_directions` + `bicycling` | 可用时优先；失败再降级 |

**高德 MCP 在本 skill 中的定位**：
1. `maps_geo`：做中国大陆地址解析
2. `maps_transit`：补充公交/地铁/铁路换乘说明
3. `maps_distance`：辅助判断是步行、打车还是城际段

**不要假设高德 MCP 会返回可直接写入 KML 的 polyline。**
本 skill 不使用 `maps_direction_transit_integrated` / `maps_direction_driving` / `maps_direction_walking` 这套旧工具名，也不依赖高德返回折线字符串。

### 非中国大陆地区（香港、台湾、日本、欧美等）

Google Maps `transit` mode **正常可用**。地铁、公交、火车等路段直接使用 `transit` mode 调用 `maps_directions`，可获取精确的公共交通路线折线。

### 混合策略（跨境行程）

当行程同时包含中国大陆和非大陆路段时：
- **中国大陆段**：高德 MCP 做地理编码 / 换乘信息，Google `walking` 或 `driving` 获取折线
- **非大陆段**：Google Maps MCP 全量（编码 + 路线），`transit` 可用
- **跨境段处理**（实战经验）：
  - Google `driving` 跨深港**不可用**（返回 No route found）
  - 正确做法：拆分为两段——口岸两侧分别调用 API，口岸内部直线连接
  - 例如 西九龙站→深圳北：HK段用 `transit` → 深圳湾口岸(HK侧)；大陆段用 `driving` 深圳湾→深圳北
- **跨境高铁**：Google `transit` 不支持广深港高铁跨境段，用上述拆分策略替代
- **坐标统一**：高德返回 GCJ-02 需转 WGS-84，Google 返回 WGS-84 直接使用

## 设计原则

### 1. 直线的唯一适用场景 = 飞机

**除飞机外，所有路段都必须获取真实路线折线。** 不允许因为 API 调用麻烦就用直线代替。

- **飞机** → 直线连接（半透明样式）
- **所有其他交通方式**（步行/打车/地铁/高铁/公交/骑行） → 必须调用 `maps_directions`
- 如果 API 调用失败 → 用 `driving` mode 重试 → 仍失败才降级为直线 + 标注 `[路线近似]`

### 2. 交通方式推断优先级

用户行程文档可能不明确标注每段使用什么交通方式。按以下优先级推断：

1. **用户明确标注的**：遵从用户选择
2. **城市内中长距离（3km-30km）**：优先地铁 → 其次打车
3. **城市内短距离（<3km）**：优先步行 → 其次打车
4. **城际（30km+有高铁站）**：高铁
5. **城际（无高铁站）**：长途巴士/驾车

### 3. 路线连贯性保证

**所有站点之间的路线必须连贯，不允许断链！**

- 如果行程文档中两个站点之间的交通方式会导致路线断开（如用户只写了"高铁 深圳北→常平"，但没写怎么从上一个站点到深圳北站），AI 必须**主动补充连接路线**
- 补充规则：短距离用步行，中距离用打车
- 在补充路段的 name 中标注 `[AI补充]`，如 `🚶 格炎科技 → 深圳北站 [AI补充]`

### 4. 颜色按交通方式区分

路线颜色**按交通方式区分**（不按天）。每天通过 `<Folder>` 图层区分。

### 5. 方向的表达

KML/Google My Maps 不支持线条上的箭头。方向通过以下方式表达：
- 路线 name 用箭头符号：`🚕 酒店 → 机场`
- description 标注起止和行进方向

#### 方向箭头标记（可选增强）

对较长的路线段，可在路线中点放置一个方向指示 Placemark：

```xml
<Placemark>
  <name>▶</name>
  <description><![CDATA[🚕 驾车方向]]></description>
  <styleUrl>#arrow-marker</styleUrl>
  <Point><coordinates>中点经度,中点纬度,0</coordinates></Point>
</Placemark>
```

箭头图标样式：
```xml
<Style id="arrow-marker">
  <IconStyle>
    <scale>0.6</scale>
    <Icon><href>https://maps.google.com/mapfiles/kml/shapes/arrow.png</href></Icon>
  </IconStyle>
  <LabelStyle><scale>0</scale></LabelStyle>  <!-- 隐藏文字标签 -->
</Style>
```

## 工作流程

### 1. 解析行程 + 推断交通方式

```
对于每一天：
  - 提取每个站点（名称、地址、时间）
  - 确定站点之间的交通方式（用户标注 > 智能推断）
  - 检查连贯性：相邻站点之间是否都有交通方式？缺失的自动补充
```

### 2. 批量地理编码

使用 `maps_batch_geocode` 获取所有地点坐标（单次最多50个，超过则分批）。

### 3. 获取真实路线折线（最关键步骤）

**每段路线都必须调用 API！** 根据地区选择不同策略：

```
对于每段路线：
  1. 判断所在地区，确定 mode：

     【非中国大陆地区】直接用 Google Maps，transit 正常可用：
     - 步行/徒步        → mode: "walking"
     - 打车/驾车/出租    → mode: "driving"
     - 地铁/港铁/公交    → mode: "transit"  ✅ 可获取精确公交路线
     - 高铁/火车        → mode: "transit"  ✅
     - 骑行/单车        → mode: "bicycling"
     - 飞机             → 不调用，直线连接

     【中国大陆 + 有高德 MCP】按“高德做说明，Google 做折线”：
     - 地铁/公交/高铁    → 高德 `maps_transit` 读换乘信息 + Google `driving` 获取折线形状
     - 步行             → Google `walking`
     - 打车/驾车        → Google `driving`
     - 骑行             → Google `bicycling`，失败再降级为 `driving`
     - ⚠️ 只有高德 `maps_geo` 返回 GCJ-02，写入 KML 前必须转换为 WGS-84

     【中国大陆 + 无高德 MCP】降级用 Google driving：
     - 步行             → mode: "walking"
     - 骑行             → mode: "bicycling"（失败再降级 `driving`）
     - 其他所有         → mode: "driving"（仅获取路线形状）
     - 飞机             → 不调用，直线连接

  2. `driving` 模式**先不带** `departure_time` 调用；只有当前 provider 明确支持时，才可在失败后补一个未来 `departure_time` 重试
     - 如果补 `departure_time` 后出现 400 / validation error，立即去掉该字段并回退到普通 `driving`
     - `walking` / `bicycling` 不要求 `departure_time`

  3. 从响应中提取路线折线（见下方提取方法）

  4. KML 中使用实际交通方式对应的样式（不是 API mode 的样式！）
```

**⚠️ 重要**：步行路线必须用 `walking` mode，不要用 `driving`。`driving` 会走机动车道导致路线绕远，步行路线可以走小路、步行街、天桥等。

**关键理解**：中国大陆降级策略下，用 `driving` mode 调 API 只是为了获取路线形状。KML 中标注的样式仍然使用用户实际的交通方式。

### 4. 提取路线折线 + 抽稀

从 directions 响应的 `encodedPolyline` 字段提取路线坐标。**所有工具函数已固化在 `scripts/kml_utils.py` 中**，可直接 import 使用：

```python
# 将 scripts/kml_utils.py 复制到工作目录后 import
from kml_utils import decode_polyline, simplify_to_max, polyline_to_kml_coords, KmlBuilder

# 解码 → 抽稀 → KML 坐标（一步完成）
coords_str, raw_count, simplified_count = polyline_to_kml_coords(encoded_polyline)
```

> **⚠️ 必须抽稀！** Google My Maps 在每个顶点画黑点，500+ 点 → 密集黑点带 + 严重卡顿。
> `kml_utils.py` 内置 Douglas-Peucker 算法，自动抽稀到 60 个点（路线形状几乎无损）。

| 优化效果 | 原始 | 抽稀后 | 减少率 |
|---------|------|--------|--------|
| 深圳北→常平 | 527 | 59 | 89% |
| 瀛通→深圳北 | 498 | 60 | 88% |
| 酒店→机场 | 259 | 60 | 77% |

**备选提取方法**（当 `encodedPolyline` 不可用时）：

1. **使用 `steps` 数组**（精度较低但仍然是折线）：收集每个 step 的 `startLocation` 和 `endLocation` 坐标，按顺序连接
2. **纯文本摘要降级**（仅包含距离、时间描述）：从文本中提取起终点坐标，中间用直线连接，标注 `[路线近似]`

### 5. 组装 KML 文件

核心要点：
- 每天一个 `<Folder>`（地图中按天勾选显示/隐藏）
- 每个站点一个 `<Placemark>` + `<Point>`，description 含日程信息
- 每段路线一个 `<Placemark>` + `<LineString>`
- **路线按实际交通方式着色**（不按 mode，不按天）
- **⚠️ KML 坐标格式：`lng,lat,0`（经度在前！与 API 返回的 lat,lng 相反）**
- 路线 name 使用方向箭头：`🚕 A → B`

### 6. 日程信息嵌入

**将行程日程深度嵌入地图**，让地图成为可操作的行程指南。

#### 站点 description 模板

每个站点 Placemark 的 `<description>` 应包含完整日程信息：

```xml
<description><![CDATA[
<b>📅 Day1 | 12:00-14:00</b><br/>
<b>停留</b>：2小时<br/>
📍 民治牛栏前大厦副楼4F A306<br/>
<hr/>
<b>🎯 任务清单</b>：<br/>
① 手环实物上手体验<br/>
② 万级批量报价<br/>
③ 🔴网关方案确认<br/>
④ 拿样机2-3只<br/>
<hr/>
<b>📍 下一站</b>：深圳北站<br/>
<b>🚕 交通</b>：打车 ~20min ¥25-40<br/>
<b>⏰ 出发</b>：13:45（预留15min缓冲）
]]></description>
```

关键字段：
- **所在天 + 时间段** — 让用户知道什么时候来这里
- **停留时间** — 预计待多久
- **任务清单** — 到了之后要做什么
- **下一站信息** — 含交通方式、费用、出发时间

#### 路线 description 模板（⚠️ 必须填充！）

> **每条路线都必须有 description！** 包含出发时间、交通方式、耗时、费用、上车点。
> 用户在 Google My Maps 点击路线时能直接看到完整的交通指引。

```xml
<description><![CDATA[
<b>🚕 打车</b> | ~30min ¥50-70<br/>
⏰ 11:15出发<br/>
📍 粤塔X门口上车 → 民治牛栏前大厦副楼4F
]]></description>
```

**路线 description 必须包含的字段**：

| 字段 | 示例 | 说明 |
|------|------|------|
| 交通方式 | `<b>🚕 打车</b>` | 粗体+emoji |
| 预计耗时 | `~30min` | 包含「~」表示约 |
| 费用 | `¥50-70` 或 `HK$8` | 按当地货币 |
| 出发时间 | `⏰ 11:15出发` | 用⏰emoji前缀 |
| 上车点/参照物 | `📍 T3到达厅打车` | 用📍emoji前缀 |
| 注意事项 | `⚠️ 带好港澳通行证` | 可选，用⚠️前缀 |

### 7. 输出与使用

- 保存为 `.kml`，UTF-8 编码
- **导入后颜色可能需要手动调整**（Google My Maps 样式支持有限）

#### 导入 Google My Maps

1. 打开 [mymaps.google.com](https://mymaps.google.com)
2. 新建地图 → 导入 → 选择 `.kml` 文件
3. **导入后手动检查颜色**：Google My Maps 对 KML 样式支持有限，可能需要手动调整线条颜色和宽度。点击图层中的线条 → 样式 → 修改颜色
4. 每个 Folder 会变成一个图层，可按天勾选显示/隐藏

#### 手机端使用

1. 打开 Google Maps app → 已保存 → 地图 → 选择你的自定义地图
2. **导航方式**：点击地图上的标记点 → 选择「导航」→ Google Maps 会启动标准导航
3. ⚠️ **Google My Maps 不支持沿自定义路线的逐段导航**，只支持点到点导航。解决方案：按顺序点击每个站点手动导航

#### 如需精确导航

如果需要沿自定义路线的逐段导航（如骑行/徒步），推荐使用支持 KML/GPX 导入的第三方 app：
- **OsmAnd**（Android/iOS）— 支持 KML 导入 + 离线导航
- **Maps.me**（Android/iOS）— 支持离线地图 + 路线导入

## 交通方式样式方案

| 交通方式 | Style ID | 颜色 (aabbggrr) | RGB | 线宽 | directions mode |
|----------|----------|-----------------|-----|------|-----------------|
| 🚶 步行 | `route-walking` | `ff00cc88` | `#88cc00` 黄绿 | 3 | `walking` |
| 🚕 打车/驾车 | `route-driving` | `ff0000cc` | `#cc0000` 深红 | 4 | `driving` |
| 🚇 地铁/港铁 | `route-metro` | `ffff8800` | `#0088ff` 蓝色 | 5 | `driving`⚠️ |
| 🚌 公交/巴士 | `route-bus` | `ffcc9900` | `#0099cc` 青蓝 | 4 | `driving`⚠️ |
| 🚄 高铁/火车 | `route-rail` | `ffaa3388` | `#8833aa` 紫色 | 5 | `driving`⚠️ |
| 🚲 骑行 | `route-cycling` | `ff00aaff` | `#ffaa00` 橙色 | 3 | `bicycling` |
| ✈️ 飞机 | `route-air` | `880000cc` | `#cc0000` 半透明红 | 3 | 不调用(直线) |
| 🚡 缆车/轮渡 | `route-ferry` | `8800aaff` | `#ffaa00` 半透明橙 | 3 | 不调用(直线) |
| ⚠️ 降级 | `route-approximate` | `88888888` | `#888888` 半透明灰 | 2 | — |

> ⚠️ 标记的表示：实际用 `driving` mode 调 API 获取路线形状，但在 KML 中用对应交通方式的样式标注。

### KML Style 定义

```xml
<Style id="route-walking">
  <LineStyle><color>ff00cc88</color><width>3</width></LineStyle>
</Style>
<Style id="route-driving">
  <LineStyle><color>ff0000cc</color><width>4</width></LineStyle>
</Style>
<Style id="route-metro">
  <LineStyle><color>ffff8800</color><width>5</width></LineStyle>
</Style>
<Style id="route-bus">
  <LineStyle><color>ffcc9900</color><width>4</width></LineStyle>
</Style>
<Style id="route-rail">
  <LineStyle><color>ffaa3388</color><width>5</width></LineStyle>
</Style>
<Style id="route-cycling">
  <LineStyle><color>ff00aaff</color><width>3</width></LineStyle>
</Style>
<Style id="route-air">
  <LineStyle><color>880000cc</color><width>3</width></LineStyle>
</Style>
<Style id="route-ferry">
  <LineStyle><color>8800aaff</color><width>3</width></LineStyle>
</Style>
<Style id="route-approximate">
  <LineStyle><color>88888888</color><width>2</width></LineStyle>
</Style>
<Style id="arrow-marker">
  <IconStyle>
    <scale>0.6</scale>
    <Icon><href>https://maps.google.com/mapfiles/kml/shapes/arrow.png</href></Icon>
  </IconStyle>
  <LabelStyle><scale>0</scale></LabelStyle>
</Style>
```

### 映射规则

```
路线 Placemark：
  步行/徒步      → styleUrl: #route-walking   name: "🚶 A → B"
  打车/驾车/出租  → styleUrl: #route-driving   name: "🚕 A → B"
  地铁/港铁      → styleUrl: #route-metro     name: "🚇 A → B"
  公交/巴士      → styleUrl: #route-bus       name: "🚌 A → B"
  高铁/火车      → styleUrl: #route-rail      name: "🚄 A → B"
  骑行/单车      → styleUrl: #route-cycling   name: "🚲 A → B"
  飞机          → styleUrl: #route-air       name: "✈️ A → B"
  缆车/轮渡     → styleUrl: #route-ferry     name: "🚡 A → B"
  AI补充段      → 对应交通方式样式            name: "🚶 A → B [AI补充]"
  降级/近似      → styleUrl: #route-approximate name: "⚠️ A → B [路线近似]"
```

## MCP 工具使用清单

### Google Maps 能力层（MCP 优先，HTTP fallback 允许）

| 工具 | 用途 | 注意事项 |
|------|------|----------|
| `maps_batch_geocode` | 批量获取站点坐标 | 最多50个/次 |
| `maps_directions` | 获取两点间真实路线折线 | 中国大陆用 driving/walking；非中国大陆 transit 可用 |
| `maps_geocode` | 单个地点编码 | batch_geocode 不可用时的备用 |
| `maps_distance_matrix` | 批量计算距离/时间 | 辅助推断交通方式（可选） |
| `maps_search_places` | 搜索地点 | 地址不明确时辅助定位（可选） |

#### 当 MCP 不可用时：Google HTTP API 直连 fallback

如果当前 session 没有 `google-maps` MCP，但环境中有 `GOOGLE_MAPS_API_KEY`，可直接使用：

| HTTP API | 用途 | 关键字段 |
|----------|------|----------|
| Geocoding API | 地址 → 坐标 | `status`, `results[0].geometry.location` |
| Routes API v2 `directions/v2:computeRoutes` | 获取真实路线折线 | `routes[0].polyline.encodedPolyline` |

**推荐最小字段掩码**：

```text
routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline,routes.legs.polyline.encodedPolyline
```

**PowerShell 最小探针**：

```powershell
$apiKey = [Environment]::GetEnvironmentVariable('GOOGLE_MAPS_API_KEY', 'Process')
if (-not $apiKey) { $apiKey = [Environment]::GetEnvironmentVariable('GOOGLE_MAPS_API_KEY', 'User') }
```

> ⚠️ 在当前 Codex 环境里，用户级环境变量可能存在，但不会自动注入到每个新进程；需要像上面这样显式读取后再赋给 `$env:GOOGLE_MAPS_API_KEY`。

### 高德地图 MCP（`amap-maps`）— 中国大陆辅助信息源

如果项目配置了高德 MCP，把它视为**中国大陆地址与换乘信息补充源**，而不是折线来源：

| 工具 | 用途 | 注意事项 |
|------|------|----------|
| `maps_geo` | 地理编码 | 中国大陆优先；返回 GCJ-02 |
| `maps_transit` | 公交/地铁/高铁换乘信息 | 用于 description 文案，不作为 KML 折线 |
| `maps_distance` | 距离估算 | 可选，用于推断交通方式 |

**⚠️ 高德坐标系警告**：高德使用 GCJ-02 坐标系（"火星坐标"），KML 使用 WGS-84。写入 KML 前**必须转换**！

#### GCJ-02 → WGS-84 转换

算法已固化在 `scripts/kml_utils.py` 中，直接 import：

```python
from kml_utils import gcj02_to_wgs84, gcj02_to_wgs84_coord

wgs_lat, wgs_lon = gcj02_to_wgs84(gcj_lat, gcj_lon)
coord_str = gcj02_to_wgs84_coord(gcj_lat, gcj_lon)  # 返回 'lng,lat,0'
```

#### 高德响应使用边界

当前 skill **不解析高德 polyline**，也不依赖任何 `maps_direction_*` 旧接口。

高德返回值在这里仅用于：
1. 读取地名、站名、换乘方式、票价、耗时
2. 帮助判断该路段是否应标成地铁 / 公交 / 高铁
3. 在中国大陆地址模糊时提高 geocode 命中率

一旦需要写 `<LineString>`，回到 Google `maps_directions` 提取 `encodedPolyline`。

#### 高德 MCP 配置方法

```json
{
  "mcpServers": {
    "amap-maps": {
      "command": "npx",
      "args": ["-y", "@amap/amap-maps-mcp-server"],
      "env": {
        "AMAP_MAPS_API_KEY": "你的高德API Key"
      }
    }
  }
}
```

申请 Key：[高德开放平台](https://lbs.amap.com/) → 创建「Web 服务」应用 → 获取 Key。免费额度足够中小项目使用。

## 图标选择参考

```
机场/飞机  → https://maps.google.com/mapfiles/kml/shapes/airports.png
酒店/住宿  → https://maps.google.com/mapfiles/kml/shapes/lodging.png
火车站    → https://maps.google.com/mapfiles/kml/shapes/rail.png
考察/工厂  → https://maps.google.com/mapfiles/kml/shapes/target.png
景点/星标  → https://maps.google.com/mapfiles/kml/shapes/star.png
餐饮      → https://maps.google.com/mapfiles/kml/shapes/dining.png
购物      → https://maps.google.com/mapfiles/kml/shapes/shopping.png
学校      → https://maps.google.com/mapfiles/kml/shapes/schools.png
口岸/边境  → https://maps.google.com/mapfiles/kml/shapes/polygon.png
方向箭头  → https://maps.google.com/mapfiles/kml/shapes/arrow.png
灵异/禁止  → https://maps.google.com/mapfiles/kml/shapes/forbidden.png
```

## 降级策略

| 失败场景 | 处理 |
|----------|------|
| 高德 transit 不可用/失败 | 仍用 Google `driving` / `walking` 获取折线，并在 description 标注“换乘信息为估计” |
| Google driving 失败 | 换 walking mode 重试 |
| walking 也失败 | 降级为直线 + `#route-approximate` |
| 跨境路线（深圳→香港） | 分段：深圳侧用 driving，香港侧用 transit（香港支持），口岸段直线 |
| 飞机 | 正常直线连接 + `#route-air` |
| 缆车/轮渡 | 正常直线连接 + `#route-ferry` |
| API 返回空结果 | 直线连接 + `#route-approximate`，description 说明"该路段无法获取真实路线" |
| API 限额耗尽 | 后续路段降级为直线，告知用户 |

## 注意事项

1. **中国大陆 transit 不可用**：Google Maps 不覆盖；高德只补换乘信息，折线用 Google `driving`
2. **非中国大陆 transit 正常可用**：香港、日本、欧美等地区直接用 Google `transit`
3. **`departure_time` 不是默认必填**：`driving` 先直接调用；只有当前 provider 明确支持时才在失败后做 future `departure_time` 重试。若因此触发 400，则立即去掉该字段
4. **高德坐标转换**：高德返回 GCJ-02，KML 要求 WGS-84，必须转换（差异约 500-700 米！）
5. **坐标顺序**：API 返回 `lat, lng`，KML 要求 `lng, lat, 0`——务必交换
6. **颜色格式**：KML 用 `aabbggrr`（不是 RGB），转换公式 `#RRGGBB` → `ffBBGGRR`
7. **路线连贯**：确保每天的所有站点之间都有路线连接，不允许断链
8. **Google My Maps 限制**：导入后颜色可能被重置，需手动调整
9. **⚠️ 必须 polyline 抽稀**：Google My Maps 在每个顶点画黑点，不抽稀会严重卡顿
10. **路线 description 必填**：每条路线必须含出发时间、方式、费用、上车点
11. **跨境路线不能一次 API 解决**：必须在口岸处拆分为两段，分别调用
12. **高德 MCP 不作为折线来源**：仅用于地理编码和换乘方案信息，折线仍需 Google
13. **Python 控制台 GBK 编码问题**：Windows 下用 `$env:PYTHONIOENCODING='utf-8'` 解决
14. **KML 文件大小**：真实路线折线点数多，单个 KML 可能达 200KB+，Google My Maps 支持最大 5MB
15. **颜色图例说明**：建议在地图描述（description）中附上交通方式颜色图例，方便使用者理解
16. **步行 mode 不要用 driving 替代**：`walking` 走人行道和步行路径，`driving` 走机动车道会绕远

## 脚本工具库

**`scripts/kml_utils.py`** — 可复用的 KML 生成工具库（无外部依赖，纯标准库）。

复制到项目工作目录后 `from kml_utils import ...` 使用，或直接 `python kml_utils.py` 运行自检。

| 模块 | 函数 | 功能 |
|------|------|------|
| 坐标转换 | `gcj02_to_wgs84(lat, lon)` | GCJ-02 → WGS-84 |
| 坐标转换 | `gcj02_to_wgs84_coord(lat, lon)` | 直接返回 KML 坐标字符串 |
| Polyline | `decode_polyline(encoded)` | Google encoded polyline → [(lat, lng)] |
| 抽稀 | `simplify_to_max(points, max_pts=60)` | Douglas-Peucker 自动抽稀 |
| 一体化 | `polyline_to_kml_coords(encoded, max_pts)` | 解码 + 抽稀 + KML 坐标 |
| 构建器 | `KmlBuilder(title, description)` | KML 文件链式构建器 |

`KmlBuilder` 使用示例：
```python
from kml_utils import KmlBuilder, polyline_to_kml_coords

kml = KmlBuilder("行程路线图", "路线颜色说明...")
kml.open_folder("Day1 标题")
kml.add_point("⭐ 站点名", "116.39,39.91,0", "star", "<b>Day1</b>")
coords, _, _ = polyline_to_kml_coords(encoded_polyline)
kml.add_route("🚕 A → B", "route-driving", coords, "<b>打车</b> ~30min")
kml.close_folder()
kml.write("output.kml")
```

---

## Google My Maps 自动导入（Playwright 自动化）

KML 生成后，可通过 Playwright MCP 浏览器自动化将 KML 直接导入 Google My Maps，设置公开分享权限，返回分享链接。

### 前置条件

#### 1. Playwright MCP 可用性

检查 MCP 设置中是否已配置 `playwright` 服务器。如果未配置，需在 `settings.json` 中添加：

```json
{
  "mcpServers": {
    "playwright": {
      "command": "npx",
      "args": [
        "@playwright/mcp@latest",
        "--browser", "msedge",
        "--user-data-dir", "C:\\Users\\<YourUser>\\AppData\\Local\\Microsoft\\Edge\\User Data",
        "--no-sandbox"
      ]
    }
  }
}
```

> ⚠️ **关键参数说明**：
> - `--browser msedge`：使用 Edge 浏览器（Windows 默认已安装，Chrome 不一定有）
> - `--user-data-dir`：**必须指向用户已登录 Google 的浏览器配置文件目录**，这样 Playwright 可以继承登录态
> - `--no-sandbox`：避免沙箱限制导致的启动失败
> - **不要使用 `--headless`**：Google 会检测无头浏览器并阻止操作
> - 将示例中的 `<YourUser>` 替换成当前 Windows 用户名

#### 2. Google 账号登录状态

用户必须已在 Edge 浏览器中登录 Google 账号。验证方法：
- 手动打开 Edge → 访问 `https://mymaps.google.com` → 确认已登录
- 如果未登录，先手动登录一次

#### 3. 关闭现有 Edge 实例

> ⚠️ **Playwright 使用 `--user-data-dir` 时，不能有其他 Edge 实例使用同一配置文件**。
> 执行前必须提醒用户关闭所有 Edge 窗口，或使用独立配置文件。

**替代方案：使用独立配置文件**（推荐）

创建一个专用的浏览器配置文件目录，首次使用时手动登录 Google，之后自动化不再需要关闭主浏览器：

```json
{
  "mcpServers": {
    "playwright": {
      "command": "npx",
      "args": [
        "@playwright/mcp@latest",
        "--browser", "msedge",
        "--user-data-dir", "C:\\Users\\<YourUser>\\.playwright-mymaps-profile",
        "--no-sandbox"
      ]
    }
  }
}
```

首次运行后浏览器会打开，手动登录 Google 账号，之后的自动化操作都会继承这个登录态。

### 自动化工作流程

#### 阶段 0：环境准备

1. 确认 KML 文件路径存在且可读
2. 确认 Playwright MCP 服务器已配置并可用
3. **提醒用户关闭 Edge 浏览器**（如果使用主配置文件）
4. 确认 KML 文件大小不超过 5MB（Google My Maps 限制）

#### 阶段 1：导航到 Google My Maps

使用 Playwright MCP 工具执行：

```
1. browser_navigate → https://www.google.com/maps/d/u/0/
2. 等待页面加载，检查是否已登录
3. 如果出现登录页面 → 停止，提示用户先手动登录
```

**登录状态判断**：
- ✅ 已登录：页面会显示 "Create a new map" 或 "创建新地图" 按钮
- ❌ 未登录：会重定向到 `accounts.google.com`

#### 阶段 2：创建新地图并导入 KML

```
1. browser_click → "Create a new map" / "创建新地图" 按钮
2. 等待地图编辑器加载
3. browser_click → "Import" / "导入" 链接（在图层面板中）
4. browser_file_upload → 选择 KML 文件路径
5. 等待导入完成（观察图层面板中出现新数据）
```

**详细步骤参见** [references/mymaps-ui-guide.md](references/mymaps-ui-guide.md)

#### 阶段 3：设置地图标题

```
1. browser_click → 点击 "Untitled map" / "无标题地图" 标题
2. browser_type → 输入地图名称（从 KML 的 <name> 元素提取）
3. browser_click → 保存/确认
```

#### 阶段 4：设置公开分享

```
1. browser_click → "Share" / "分享" 按钮
2. 等待分享对话框出现
3. browser_click → "Change" / "更改" 链接（在"General access"/"常规访问权限"区域）
4. browser_click → 选择 "Anyone with the link" / "知道链接的任何人"
5. browser_click → 确认/保存设置
6. browser_snapshot → 提取分享链接 URL
```

#### 阶段 5：提取分享链接

分享链接格式通常为：
```
https://www.google.com/maps/d/u/0/viewer?mid=XXXXXXXXXX
```

从分享对话框中复制链接，或从浏览器地址栏提取 `mid` 参数构造查看链接。

#### 阶段 6：清理

```
1. 向用户返回分享链接
2. 关闭浏览器标签页（可选）
```

### Playwright MCP 工具使用清单

| 工具 | 用途 | 关键参数 |
|------|------|----------|
| `browser_navigate` | 导航到 My Maps | url |
| `browser_snapshot` | 获取页面结构快照 | — |
| `browser_click` | 点击按钮/链接 | element (accessibility ref) |
| `browser_type` | 输入文字 | element, text |
| `browser_file_upload` | 上传 KML 文件 | paths[] |
| `browser_wait` | 等待元素出现 | time (ms) |
| `browser_tab_list` | 列出标签页 | — |
| `browser_close` | 关闭浏览器 | — |

### 自动化故障处理

| 问题 | 解决方案 |
|------|----------|
| 未登录 Google | 停止自动化，提示用户先在浏览器手动登录 |
| Edge 被占用 | 提示用户关闭所有 Edge 窗口，或使用独立配置文件 |
| CAPTCHA / 验证 | 停止自动化，提示用户手动完成验证后重试 |
| KML 导入失败 | 检查文件大小（<5MB）、格式是否合法 |
| 分享按钮找不到 | 使用 `browser_snapshot` 重新检查页面结构 |
| 页面语言不同 | 同时匹配中英文按钮文本 |
| 超时 | 增加 `browser_wait` 时间或重试 |

### 自动化注意事项

1. **不能使用无头模式**：Google 会检测 headless 浏览器并阻止自动化
2. **浏览器配置文件锁定**：同一个 `user-data-dir` 只能被一个浏览器实例使用
3. **Google ToS 风险**：频繁自动化操作可能触发 Google 安全检测，建议低频使用
4. **UI 变化**：Google My Maps 界面可能随时更新，选择器需要用 `browser_snapshot` 动态查找
5. **文件路径**：`browser_file_upload` 需要绝对路径
6. **KML 大小限制**：Google My Maps 单文件不超过 5MB，单图层不超过 2000 个要素
7. **首次使用推荐操作**：先执行一次环境检查（见 references/setup-checklist.md）
