# KML 文件结构参考

## 完整文件骨架

```xml
<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
<Document>
  <name>地图标题</name>
  <description><![CDATA[
    路线颜色说明：<br/>
    🟥 深红 = 打车/驾车<br/>
    🟩 黄绿 = 步行<br/>
    🟦 蓝色 = 地铁/港铁<br/>
    🟪 紫色 = 高铁<br/>
    ⬜ 灰色 = 路线近似
  ]]></description>

  <!-- 按交通方式定义路线样式 -->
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
  <Style id="route-approximate">
    <LineStyle><color>88888888</color><width>2</width></LineStyle>
  </Style>

  <!-- 站点图标样式 -->
  <Style id="hotel">...</Style>
  <Style id="airport">...</Style>

  <!-- 每天一个 Folder -->
  <Folder>
    <name>📅 Day1 标题</name>

    <!-- 站点标记（含日程信息） -->
    <Placemark>
      <name>⭐ 站点名称</name>
      <description><![CDATA[
        <b>📅 Day1 | 10:00-12:00</b><br/>
        <b>停留</b>：2小时<br/>
        <hr/>
        <b>🎯 任务</b>：<br/>
        ① 任务A<br/>② 任务B<br/>
        <hr/>
        <b>📍 下一站</b>：下一站名<br/>
        <b>🚕 交通</b>：打车 ~20min ¥25-40<br/>
        <b>⏰ 出发</b>：11:45
      ]]></description>
      <styleUrl>#target</styleUrl>
      <Point><coordinates>经度,纬度,0</coordinates></Point>
    </Placemark>

    <!-- 路线（按交通方式着色，用真实折线坐标） -->
    <Placemark>
      <name>🚕 站点A → 站点B</name>
      <description><![CDATA[
        <b>🚕 打车</b><br/>
        <b>距离</b>：8.5km<br/>
        <b>时间</b>：~20min<br/>
        <b>费用</b>：¥25-40
      ]]></description>
      <styleUrl>#route-driving</styleUrl>
      <LineString>
        <tessellate>1</tessellate>
        <coordinates>
经度1,纬度1,0
经度2,纬度2,0
经度3,纬度3,0
        </coordinates>
      </LineString>
    </Placemark>
  </Folder>
</Document>
</kml>
```

## 坐标格式

KML 坐标固定为 **经度,纬度,海拔**（Longitude, Latitude, Altitude）：

```xml
<!-- ⚠️ 注意：经度在前！与 Google Maps API 返回的 lat,lng 顺序相反 -->
<coordinates>114.1751417,22.29344,0</coordinates>

<!-- LineString 中多个点用换行分隔 -->
<coordinates>
113.944774,22.505791,0
114.1751417,22.29344,0
</coordinates>
```

## 颜色格式

KML 颜色为 `aabbggrr`（Alpha, Blue, Green, Red），**不是** RGB：

```
转换公式：RGB #RRGGBB → KML ffBBGGRR

不透明红色：ff0000ff  （RGB #ff0000）
不透明蓝色：ffff0000  （RGB #0000ff）
不透明绿色：ff00ff00  （RGB #00ff00）
半透明红色：880000ff  （Alpha=88）
```

## 从 directions API 提取路线

### 响应格式

`maps_directions` 返回 JSON，关键字段：

```json
{
  "routes": [{
    "legs": [{
      "polyline": {
        "encodedPolyline": "编码字符串（数百个坐标点）"
      },
      "steps": [
        {
          "startLocation": {"latLng": {"latitude": 22.61, "longitude": 114.03}},
          "endLocation": {"latLng": {"latitude": 22.60, "longitude": 114.03}},
          "navigationInstruction": {"instructions": "向东南行驶"}
        }
      ]
    }],
    "polyline": {
      "encodedPolyline": "完整路线的编码折线"
    }
  }]
}
```

### 提取优先级

1. **`routes[0].polyline.encodedPolyline`** — 整条路线的编码折线（最精确）
2. **`routes[0].legs[0].polyline.encodedPolyline`** — 同上
3. **`routes[0].legs[0].steps`** — 逐步坐标点

### 编码折线 → KML 坐标

```
1. 调用 decode_polyline() 得到 [(lat, lng), ...]
2. 交换顺序：KML 要求 lng,lat,0
3. 写入 <LineString><coordinates> 中
```

完整解码算法见 SKILL.md「提取路线折线」章节。

## 区域 API 限制

### 中国大陆
- **Google `transit` mode 在实测中通常不可用或直接无结果**，不要把大陆公共交通折线建立在它之上
- **高德 MCP 的定位**：`maps_geo` 做编码，`maps_transit` 补换乘信息
- **折线获取方案**：仍用 Google `driving` / `walking` / `bicycling`
- **注意**：Google `driving` 先直接调用；仅当当前 provider 明确支持时，才可在失败后补一个未来 `departure_time`。如果补参后报 400，应立即去掉该字段重试
- **高德坐标**：返回 GCJ-02，写入 KML 前必须转换为 WGS-84（差异约500-700米）

### 非中国大陆（香港、日本、欧美等）
- **Google `transit` mode 正常可用**，可获取精确公交/地铁/铁路路线

## 交通方式 → 完整对照表

### 非中国大陆地区

| 行程描述 | API mode | KML style | name emoji |
|----------|----------|-----------|------------|
| 步行/徒步 | `walking` | `#route-walking` | 🚶 |
| 打车/驾车 | `driving` | `#route-driving` | 🚕 |
| 地铁/港铁 | `transit` ✅ | `#route-metro` | 🚇 |
| 公交/巴士 | `transit` ✅ | `#route-bus` | 🚌 |
| 高铁/火车 | `transit` ✅ | `#route-rail` | 🚄 |
| 骑行/单车 | `bicycling` | `#route-cycling` | 🚲 |
| 飞机 | 不调用(直线) | `#route-air` | ✈️ |

### 中国大陆（有高德 MCP）

| 行程描述 | 调用工具 | KML style | 坐标注意 |
|----------|----------|-----------|----------|
| 地理编码 | 高德 `maps_geo` | — | GCJ-02→WGS-84 |
| 地铁/公交/高铁路线 | 高德 `maps_transit` 读换乘信息 + Google `driving` 获取折线形状 | 对应交通样式 | Google 折线可直接写入；不默认要求 `departure_time` |
| 步行 | Google `walking` | `#route-walking` | WGS-84 直接可用 |
| 打车/驾车 | Google `driving` | `#route-driving` | WGS-84 直接可用 |
| 骑行 | Google `bicycling`（失败再降级 `driving`） | `#route-cycling` | WGS-84 直接可用 |

> ⚠️ 高德 MCP 在本 skill 中不作为 polyline 来源，仅用于编码 + 换乘信息。折线仍需 Google。

### 中国大陆（无高德 MCP - 降级）

| 行程描述 | API mode | KML style | 说明 |
|----------|----------|-----------|------|
| 步行 | Google `walking` | `#route-walking` | 走人行道 |
| 其他所有 | Google `driving` | 对应交通样式 | 仅获取路线形状 |
| 飞机 | 不调用(直线) | `#route-air` | 唯一使用直线的 |
