# 环境检查清单

首次使用前和遇到问题时，按此清单逐项排查。

## 目录

0. [Google Maps API Key / HTTP Fallback](#0-google-maps-api-key--http-fallback)
1. [Node.js 环境](#1-nodejs-环境)
2. [浏览器检测](#2-浏览器检测)
3. [Playwright MCP 配置](#3-playwright-mcp-配置)
4. [Google 登录态验证](#4-google-登录态验证)
5. [KML 文件预检](#5-kml-文件预检)

---

## 0. Google Maps API Key / HTTP Fallback

当 session 没有 `google-maps` MCP 时，不要立刻判死刑；先检查 `GOOGLE_MAPS_API_KEY` 是否可用。

**PowerShell 检查命令**：

```powershell
$processKey = [Environment]::GetEnvironmentVariable('GOOGLE_MAPS_API_KEY', 'Process')
$userKey = [Environment]::GetEnvironmentVariable('GOOGLE_MAPS_API_KEY', 'User')
$machineKey = [Environment]::GetEnvironmentVariable('GOOGLE_MAPS_API_KEY', 'Machine')
"ProcessPresent=$([bool]$processKey) UserPresent=$([bool]$userKey) MachinePresent=$([bool]$machineKey)"
```

> ⚠️ 在 Codex/子进程环境里，常见情况是 **UserPresent=True 但 ProcessPresent=False**。这不代表 key 不可用，只是需要手动注入当前进程。

**注入当前进程**：

```powershell
$env:GOOGLE_MAPS_API_KEY = [Environment]::GetEnvironmentVariable('GOOGLE_MAPS_API_KEY', 'User')
```

### 最小 Geocoding 探针

```powershell
$uri = 'https://maps.googleapis.com/maps/api/geocode/json?address=' +
  [uri]::EscapeDataString('北京市天安门') +
  '&key=' + $env:GOOGLE_MAPS_API_KEY
Invoke-RestMethod -Uri $uri -Method Get
```

预期：`status = OK`

### 最小 Routes 探针

```powershell
$headers = @{
  'X-Goog-Api-Key' = $env:GOOGLE_MAPS_API_KEY
  'X-Goog-FieldMask' = 'routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline'
}

$body = @{
  origin = @{ location = @{ latLng = @{ latitude = 39.908715; longitude = 116.397389 } } }
  destination = @{ location = @{ latLng = @{ latitude = 39.8646545; longitude = 116.3788117 } } }
  travelMode = 'WALK'
} | ConvertTo-Json -Depth 10

Invoke-RestMethod `
  -Uri 'https://routes.googleapis.com/directions/v2:computeRoutes' `
  -Method Post `
  -Headers $headers `
  -ContentType 'application/json' `
  -Body $body
```

预期：`routes[0].polyline.encodedPolyline` 非空

### `departure_time` 注意事项

- `DRIVE` 先直接调用，不要默认携带 `departure_time`
- 如果 provider 明确支持，可在失败后补 future `departure_time` 重试
- 如果补参后返回 `400 Bad Request`，立即去掉该字段回退

---

## 1. Node.js 环境

Playwright MCP 通过 `npx` 启动，需要 Node.js ≥ 18。

**检查命令**（Windows PowerShell）：
```powershell
# 如果 node 不在 PATH 中，手动指定
& "C:\Program Files\nodejs\node.exe" --version
& "C:\Program Files\nodejs\npx.cmd" --version
```

**常见问题**：
- `npx` 找不到 → 检查 `C:\Program Files\nodejs\` 是否存在
- PATH 未配置 → MCP 配置中使用完整路径替代 `npx`

**PATH 修复方案**：

如果 `npx` 无法在终端直接使用，在 MCP 配置中使用完整路径：
```json
{
  "mcpServers": {
    "playwright": {
      "command": "C:\\Program Files\\nodejs\\npx.cmd",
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

## 2. 浏览器检测

**Edge 浏览器路径**（Windows 默认安装）：
```
C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe
```

**检查命令**：
```powershell
Test-Path "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
```

**如果使用 Chrome**：
```
C:\Program Files\Google\Chrome\Application\chrome.exe
C:\Program Files (x86)\Google\Chrome\Application\chrome.exe
```

在 Playwright MCP 配置中将 `--browser` 改为 `chrome`。

**Edge 用户数据目录**：
```
C:\Users\<YourUser>\AppData\Local\Microsoft\Edge\User Data
```

**Chrome 用户数据目录**：
```
C:\Users\<YourUser>\AppData\Local\Google\Chrome\User Data
```

## 3. Playwright MCP 配置

### 推荐配置（独立配置文件，不影响日常浏览）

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

请将示例中的 `<YourUser>` 替换成当前 Windows 用户名。

### 首次使用独立配置文件的初始化

独立配置文件首次使用时需要手动登录 Google：

1. 启动 Playwright MCP 后，浏览器会打开
2. 使用 `browser_navigate` 访问 `https://accounts.google.com`
3. **告知用户**需要在弹出的浏览器窗口中手动登录 Google 账号
4. 登录完成后，配置文件会保存登录态
5. 之后的自动化操作都会继承这个登录态

### 配置验证

使用 Playwright MCP 工具快速验证：
```
browser_navigate → https://www.google.com/maps/d/u/0/
browser_snapshot → 检查是否显示 My Maps 界面
```

## 4. Google 登录态验证

在正式导入 KML 前，先验证登录态：

```
1. browser_navigate("https://www.google.com/maps/d/u/0/")
2. browser_snapshot()
3. 检查快照内容：
   - 包含 "Create a new map" → ✅ 已登录
   - 包含 "Sign in" → ❌ 未登录
```

## 5. KML 文件预检

导入前检查 KML 文件：

| 检查项 | 要求 | 检查方法 |
|--------|------|----------|
| 文件存在 | 路径可访问 | `Test-Path $kmlPath` |
| 文件大小 | < 5MB | `(Get-Item $kmlPath).Length / 1MB` |
| 文件格式 | UTF-8 XML | 检查文件头部 `<?xml` |
| 文件扩展名 | `.kml` 或 `.kmz` | 检查扩展名 |
