#!/usr/bin/env python3
"""KML 路线图生成工具库
可 import 或直接运行自检。包含 4 个核心模块：
1. GCJ-02 → WGS-84 坐标转换（中国地图必备）
2. Google Encoded Polyline 解码
3. Douglas-Peucker 折线抽稀（消除 Google My Maps 黑点卡顿）
4. KML XML 元素生成器

用法:
    from kml_utils import gcj02_to_wgs84, decode_polyline, simplify_to_max
    from kml_utils import KmlBuilder
"""
import math
import json
import sys
import xml.sax.saxutils as saxutils

# ============================================================
# 1. GCJ-02 → WGS-84 坐标转换
#    高德地图使用 GCJ-02（火星坐标），KML 使用 WGS-84
#    偏差约 500-700 米，不转换会导致地图偏移
# ============================================================
_A = 6378245.0
_EE = 0.00669342162296594323

def _transform_lat(x, y):
    r = -100.0 + 2*x + 3*y + 0.2*y*y + 0.1*x*y + 0.2*math.sqrt(abs(x))
    r += (20*math.sin(6*x*math.pi) + 20*math.sin(2*x*math.pi)) * 2/3
    r += (20*math.sin(y*math.pi) + 40*math.sin(y/3*math.pi)) * 2/3
    r += (160*math.sin(y/12*math.pi) + 320*math.sin(y*math.pi/30)) * 2/3
    return r

def _transform_lon(x, y):
    r = 300.0 + x + 2*y + 0.1*x*x + 0.1*x*y + 0.1*math.sqrt(abs(x))
    r += (20*math.sin(6*x*math.pi) + 20*math.sin(2*x*math.pi)) * 2/3
    r += (20*math.sin(x*math.pi) + 40*math.sin(x/3*math.pi)) * 2/3
    r += (150*math.sin(x/12*math.pi) + 300*math.sin(x/30*math.pi)) * 2/3
    return r

def gcj02_to_wgs84(gcj_lat, gcj_lon):
    """GCJ-02(高德) → WGS-84(KML/Google Earth)，精度约1-5米"""
    dlat = _transform_lat(gcj_lon - 105.0, gcj_lat - 35.0)
    dlon = _transform_lon(gcj_lon - 105.0, gcj_lat - 35.0)
    radlat = gcj_lat / 180.0 * math.pi
    magic = math.sin(radlat)
    magic = 1 - _EE * magic * magic
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((_A * (1 - _EE)) / (magic * sqrtmagic) * math.pi)
    dlon = (dlon * 180.0) / (_A / sqrtmagic * math.cos(radlat) * math.pi)
    return gcj_lat - dlat, gcj_lon - dlon

def gcj02_to_wgs84_coord(gcj_lat, gcj_lon):
    """转换并返回 KML 坐标字符串 'lng,lat,0'"""
    lat, lon = gcj02_to_wgs84(gcj_lat, gcj_lon)
    return f"{lon:.6f},{lat:.6f},0"

# ============================================================
# 2. Google Encoded Polyline 解码
# ============================================================

def decode_polyline(encoded):
    """Google Encoded Polyline → [(lat, lng), ...]"""
    points = []
    index, lat, lng = 0, 0, 0
    while index < len(encoded):
        for is_lng in range(2):
            shift, result = 0, 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1f) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lng == 0:
                lat += delta
            else:
                lng += delta
        points.append((lat / 1e5, lng / 1e5))
    return points

# ============================================================
# 3. Douglas-Peucker 折线抽稀
#    Google My Maps 在每个 polyline 顶点绘制黑色圆点。
#    500+ 顶点 → 密集黑点带 + 严重卡顿。
#    默认抽稀到 60 个顶点，路线形状几乎无损。
# ============================================================
DEFAULT_MAX_POINTS = 60

def _perpendicular_distance(p, a, b):
    """点 p 到线段 ab 的垂直距离"""
    if a == b:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0, min(1, ((p[0]-a[0])*dx + (p[1]-a[1])*dy) / (dx*dx + dy*dy)))
    proj_x, proj_y = a[0] + t * dx, a[1] + t * dy
    return math.hypot(p[0] - proj_x, p[1] - proj_y)

def douglas_peucker(points, epsilon):
    """递归 Douglas-Peucker 折线简化"""
    if len(points) <= 2:
        return points
    dmax, idx = 0, 0
    for i in range(1, len(points) - 1):
        d = _perpendicular_distance(points[i], points[0], points[-1])
        if d > dmax:
            dmax, idx = d, i
    if dmax > epsilon:
        left = douglas_peucker(points[:idx + 1], epsilon)
        right = douglas_peucker(points[idx:], epsilon)
        return left[:-1] + right
    return [points[0], points[-1]]

def simplify_to_max(points, max_pts=DEFAULT_MAX_POINTS):
    """自动二分搜索 epsilon，使抽稀后点数 <= max_pts"""
    if len(points) <= max_pts:
        return points
    lo, hi = 0.00001, 0.05
    for _ in range(40):
        mid = (lo + hi) / 2
        simplified = douglas_peucker(points, mid)
        if len(simplified) > max_pts:
            lo = mid
        else:
            hi = mid
    return douglas_peucker(points, hi)

def polyline_to_kml_coords(encoded, max_pts=DEFAULT_MAX_POINTS):
    """encoded polyline → 抽稀 → KML 坐标字符串
    返回: (coords_str, raw_count, simplified_count)
    """
    raw = decode_polyline(encoded)
    simplified = simplify_to_max(raw, max_pts)
    coords = "\n".join(f"{lng:.6f},{lat:.6f},0" for lat, lng in simplified)
    return coords, len(raw), len(simplified)

# ============================================================
# 4. KML XML 元素生成器
# ============================================================

# 预定义样式（交通方式 → KML 颜色 aabbggrr + 线宽）
ROUTE_STYLES = {
    "route-walking":     ("ff00cc88", 3),   # 黄绿
    "route-driving":     ("ff0000cc", 4),   # 深红
    "route-metro":       ("ffff8800", 5),   # 蓝色
    "route-bus":         ("ffcc9900", 4),   # 青蓝
    "route-rail":        ("ffaa3388", 5),   # 紫色
    "route-cycling":     ("ff00aaff", 3),   # 橙色
    "route-air":         ("880000cc", 3),   # 半透明红
    "route-ferry":       ("8800aaff", 3),   # 半透明橙（缆车/轮渡）
    "route-approximate": ("88888888", 2),   # 半透明灰
}

# 预定义图标
POINT_ICONS = {
    "airport":  "https://maps.google.com/mapfiles/kml/shapes/airports.png",
    "hotel":    "https://maps.google.com/mapfiles/kml/shapes/lodging.png",
    "rail":     "https://maps.google.com/mapfiles/kml/shapes/rail.png",
    "target":   "https://maps.google.com/mapfiles/kml/shapes/target.png",
    "star":     "https://maps.google.com/mapfiles/kml/shapes/star.png",
    "dining":   "https://maps.google.com/mapfiles/kml/shapes/dining.png",
    "shopping": "https://maps.google.com/mapfiles/kml/shapes/shopping.png",
    "school":   "https://maps.google.com/mapfiles/kml/shapes/schools.png",
    "border":   "https://maps.google.com/mapfiles/kml/shapes/polygon.png",
    "arrow":    "https://maps.google.com/mapfiles/kml/shapes/arrow.png",
}


class KmlBuilder:
    """KML 文件构建器，支持链式调用"""

    def __init__(self, title, description=""):
        self._parts = []
        self._parts.append('<?xml version="1.0" encoding="UTF-8"?>\n')
        self._parts.append('<kml xmlns="http://www.opengis.net/kml/2.2">\n<Document>\n')
        self._parts.append(f'  <name>{_esc(title)}</name>\n')
        if description:
            self._parts.append(f'  <description><![CDATA[{description}]]></description>\n')
        # 注入所有预定义样式
        for sid, (color, width) in ROUTE_STYLES.items():
            self._parts.append(
                f'  <Style id="{sid}"><LineStyle>'
                f'<color>{color}</color><width>{width}</width>'
                f'</LineStyle></Style>\n'
            )
        for sid, href in POINT_ICONS.items():
            self._parts.append(
                f'  <Style id="icon-{sid}"><IconStyle><Icon>'
                f'<href>{href}</href>'
                f'</Icon></IconStyle></Style>\n'
            )
        # 方向箭头标记样式（用于路线中点方向指示）
        self._parts.append(
            '  <Style id="arrow-marker"><IconStyle><scale>0.6</scale><Icon>'
            '<href>https://maps.google.com/mapfiles/kml/shapes/arrow.png</href>'
            '</Icon></IconStyle><LabelStyle><scale>0</scale></LabelStyle></Style>\n'
        )

    def open_folder(self, name):
        self._parts.append(f'<Folder>\n  <name>{_esc(name)}</name>\n')
        return self

    def close_folder(self):
        self._parts.append('</Folder>\n')
        return self

    def add_point(self, name, coord, icon_id, description=""):
        """添加站点标记
        Args:
            name: 显示名称
            coord: 'lng,lat,0' 格式的坐标字符串
            icon_id: 图标 ID（不含 'icon-' 前缀），如 'airport', 'hotel'
            description: HTML 格式的描述（CDATA 包裹）
        """
        desc = f'  <description><![CDATA[{description}]]></description>\n' if description else ''
        self._parts.append(
            f'  <Placemark>\n'
            f'    <name>{_esc(name)}</name>\n'
            f'{desc}'
            f'    <styleUrl>#icon-{icon_id}</styleUrl>\n'
            f'    <Point><coordinates>{coord}</coordinates></Point>\n'
            f'  </Placemark>\n'
        )
        return self

    def add_route(self, name, style_id, coords_str, description=""):
        """添加路线折线
        Args:
            name: 显示名称，建议格式 '🚕 A → B'
            style_id: 样式 ID，如 'route-driving', 'route-walking'
            coords_str: 多行 'lng,lat,0' 格式的坐标
            description: HTML 格式的交通指引
        """
        desc = f'  <description><![CDATA[{description}]]></description>\n' if description else ''
        self._parts.append(
            f'  <Placemark>\n'
            f'    <name>{_esc(name)}</name>\n'
            f'{desc}'
            f'    <styleUrl>#{style_id}</styleUrl>\n'
            f'    <LineString>\n'
            f'      <tessellate>1</tessellate>\n'
            f'      <coordinates>\n{coords_str}\n      </coordinates>\n'
            f'    </LineString>\n'
            f'  </Placemark>\n'
        )
        return self

    def add_straight_line(self, name, coord1, coord2, style_id, description=""):
        """两点直线（仅用于飞机或极短距离）"""
        return self.add_route(name, style_id, f"{coord1}\n{coord2}", description)

    def build(self):
        """返回完整 KML 字符串"""
        return "".join(self._parts) + '</Document>\n</kml>\n'

    def write(self, filepath):
        """写入文件"""
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(self.build())
        return filepath


def _esc(text):
    """XML 转义（用于 name 等非 CDATA 字段）"""
    return saxutils.escape(str(text))


# ============================================================
# 自检：直接运行此脚本验证核心功能
# ============================================================
if __name__ == "__main__":
    print("=== kml_utils.py 自检 ===\n")

    # 1. 坐标转换测试（天安门 GCJ-02 → WGS-84）
    lat, lon = gcj02_to_wgs84(39.908722, 116.397499)
    print(f"1. GCJ-02(39.908722, 116.397499) -> WGS-84({lat:.6f}, {lon:.6f})")
    assert abs(lat - 39.907) < 0.01, "纬度偏差过大"
    assert abs(lon - 116.391) < 0.01, "经度偏差过大"
    print("   OK: 偏差在合理范围内\n")

    # 2. Polyline 解码测试
    test_poly = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
    pts = decode_polyline(test_poly)
    print(f"2. Polyline 解码: {len(pts)} 个点")
    assert len(pts) == 3, f"预期 3 个点，实际 {len(pts)}"
    print(f"   首点: ({pts[0][0]:.5f}, {pts[0][1]:.5f})")
    print("   OK\n")

    # 3. 抽稀测试
    many_pts = [(i * 0.0001, i * 0.0001 + math.sin(i * 0.01) * 0.001) for i in range(500)]
    simplified = simplify_to_max(many_pts, 60)
    print(f"3. 抽稀: 500 → {len(simplified)} 点")
    assert len(simplified) <= 60, f"抽稀失败: {len(simplified)} > 60"
    print("   OK\n")

    # 4. KML 构建器测试
    kml = KmlBuilder("测试地图", "这是一个测试")
    kml.open_folder("Day1")
    kml.add_point("测试站点", "116.397499,39.908722,0", "star", "<b>测试</b>")
    kml.add_straight_line("测试路线", "116.0,39.0,0", "117.0,40.0,0", "route-driving")
    kml.close_folder()
    xml = kml.build()
    assert '<?xml' in xml
    assert '<Folder>' in xml
    assert 'route-driving' in xml
    print(f"4. KML 构建器: 生成 {len(xml)} 字符")
    print("   OK\n")

    print("=== 全部测试通过 ===")
