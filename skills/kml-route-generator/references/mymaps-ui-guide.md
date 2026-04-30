# Google My Maps UI 自动化详细指引

本文档记录 Google My Maps 界面的关键交互点和 accessibility 节点模式，
供 Playwright MCP 的 `browser_snapshot` + `browser_click` 操作参考。

> ⚠️ Google 的 UI 随时可能变化。**每次操作前必须先用 `browser_snapshot` 确认当前页面结构**，
> 不要盲目使用硬编码选择器。以下信息是最佳实践参考，不是绝对的选择器。

## 目录

1. [导航与登录检测](#1-导航与登录检测)
2. [创建新地图](#2-创建新地图)
3. [导入 KML 文件](#3-导入-kml-文件)
4. [设置地图标题](#4-设置地图标题)
5. [设置公开分享](#5-设置公开分享)
6. [提取分享链接](#6-提取分享链接)
7. [多语言匹配策略](#7-多语言匹配策略)
8. [常见错误与恢复](#8-常见错误与恢复)

---

## 1. 导航与登录检测

### 入口 URL

```
https://www.google.com/maps/d/u/0/
```

### 登录状态判断

使用 `browser_snapshot` 后检查页面内容：

**已登录的标志**（任一即可）：
- 页面包含 "Create a new map" 文本
- 页面包含 "创建新地图" 文本
- URL 保持在 `google.com/maps/d/` 前缀
- 页面出现 "My Maps" / "我的地图" 标题

**未登录的标志**：
- URL 被重定向到 `accounts.google.com`
- 页面包含 "Sign in" / "登录" 表单
- 页面包含 "Use your Google Account" 文本

**处理流程**：
```
IF 未登录:
    停止自动化
    返回消息: "❌ Google 账号未登录。请先在 Edge 浏览器中手动访问 
    https://mymaps.google.com 并登录 Google 账号，然后重试。"
    退出
```

## 2. 创建新地图

### 操作步骤

1. **点击创建按钮**：
   - 在 My Maps 主页，找到 "Create a new map" / "创建新地图" 按钮
   - 通常是一个大型 FAB (Floating Action Button) 或卡片
   - `browser_click` 使用按钮文本定位

2. **等待编辑器加载**：
   - 地图编辑器比较重，需要等待 3-5 秒
   - 用 `browser_wait` 等待足够时间
   - 用 `browser_snapshot` 确认编辑器已加载（出现图层面板）

### 编辑器加载的标志

- 出现 "Untitled map" / "无标题地图" 标题
- 出现 "Untitled layer" / "无标题图层" 文本
- 出现 "Import" / "导入" 链接

## 3. 导入 KML 文件

### 操作步骤

1. **找到 Import 链接**：
   - 在图层面板中，新创建的图层下方会有 "Import" / "导入" 链接
   - 使用 `browser_snapshot` 找到此链接的 accessibility ref
   - `browser_click` 点击

2. **上传对话框**：
   - 点击 Import 后会出现一个文件上传对话框/拖拽区域
   - **关键**：使用 `browser_file_upload` 上传 KML 文件
   - `browser_file_upload` 的 `paths` 参数必须是**绝对路径数组**

   ```
   browser_file_upload(paths=["C:\\Users\\<YourUser>\\Desktop\\step_by_step\\调研\\深圳行\\深圳香港行路线图_v3.kml"])
   ```

3. **等待处理完成**：
   - Google My Maps 需要解析 KML 文件
   - 小文件 (<1MB) 通常 5-10 秒
   - 大文件 (1-5MB) 可能需要 30 秒以上
   - 使用 `browser_wait` + `browser_snapshot` 检查导入状态

### 导入完成的标志

- 图层面板中出现 KML 中的地标/路线名称
- 地图上出现标记点或路线
- "Import" 链接消失，被数据替代

### 导入失败的处理

- 如果出现错误消息（如 "File is too large"），记录错误并告知用户
- 如果格式不支持，建议用户检查 KML 文件规范
- 如果导入卡住超过 60 秒，重试一次

## 4. 设置地图标题

### 操作步骤

1. **点击标题区域**：
   - 默认标题为 "Untitled map" / "无标题地图"
   - `browser_click` 点击标题文本

2. **输入新标题**：
   - `browser_type` 输入地图名称
   - 标题建议从 KML 文件的 `<name>` 元素提取
   - 例如：`深圳+香港行路线图（2026.4.3-4.8）`

3. **可选：设置描述**：
   - 标题下方通常有 "Add description" / "添加说明" 链接
   - 可以添加路线颜色说明等信息

4. **保存**：
   - 点击 "Save" / "保存"
   - 或点击对话框外部自动保存

## 5. 设置公开分享

### 操作步骤（最关键，也最脆弱）

1. **点击 Share 按钮**：
   - 地图编辑器顶部工具栏中有 "Share" / "分享" 按钮
   - `browser_click` 点击

2. **等待分享对话框**：
   - `browser_wait` 等待 2-3 秒
   - `browser_snapshot` 确认对话框出现

3. **修改访问权限**：

   Google 的分享对话框有两个区域：
   - "People with access" / "有权限的人" — 不需要修改
   - "General access" / "常规访问权限" — 需要从 "Restricted" 改为 "Anyone with the link"

   步骤：
   a. 找到 "General access" 区域的 "Restricted" / "受限" 下拉菜单
   b. `browser_click` 点击下拉菜单
   c. 选择 "Anyone with the link" / "知道链接的任何人"
   d. 确认角色为 "Viewer" / "查看者"（默认值，通常不需要改）

4. **复制链接**：
   - 对话框中通常有 "Copy link" / "复制链接" 按钮
   - `browser_click` 点击
   - 或者直接从对话框中的链接文本字段提取 URL

5. **关闭对话框**：
   - `browser_click` 点击 "Done" / "完成" 按钮

### 分享链接提取备用方案

如果无法从对话框直接获取链接：
1. 关闭对话框
2. 从浏览器地址栏读取当前 URL
3. 将 `/edit` 替换为 `/viewer` 或 `/view`
4. 提取 `mid=` 参数

**URL 模式**：
```
编辑链接: https://www.google.com/maps/d/u/0/edit?mid=1ABCxyz...
查看链接: https://www.google.com/maps/d/u/0/viewer?mid=1ABCxyz...
```

## 6. 提取分享链接

最终返回给用户的分享链接应为**查看者链接**：

```
https://www.google.com/maps/d/viewer?mid=XXXXXXXXXX
```

或短链接形式：
```
https://www.google.com/maps/d/u/0/viewer?mid=XXXXXXXXXX
```

## 7. 多语言匹配策略

Google My Maps 界面语言取决于用户的 Google 账号语言设置。
使用 `browser_snapshot` 后，按以下优先级匹配：

| 操作 | 英文 | 中文 |
|------|------|------|
| 创建地图 | Create a new map | 创建新地图 |
| 导入 | Import | 导入 |
| 分享 | Share | 分享 |
| 更改权限 | Change | 更改 |
| 公开 | Anyone with the link | 知道链接的任何人 |
| 复制链接 | Copy link | 复制链接 |
| 完成 | Done | 完成 |
| 无标题 | Untitled map | 无标题地图 |
| 受限 | Restricted | 受限 |

**匹配策略**：不要猜测语言，总是先 `browser_snapshot`，然后根据实际页面内容中的文本进行匹配和点击。

## 8. 常见错误与恢复

### "This browser is not supported"
- 原因：Playwright 版本的浏览器不在 Google 白名单
- 解决：确保使用 `--browser msedge` 而非 Playwright 内置的 chromium

### CAPTCHA 或安全验证
- 原因：Google 检测到自动化行为
- 解决：停止脚本，提示用户手动完成验证，然后重试
- 预防：降低操作频率，增加随机等待时间

### "ERR_PROFILE_IN_USE" 或配置文件锁定
- 原因：另一个 Edge 实例正在使用同一配置文件
- 解决：关闭所有 Edge 实例，或使用 `--user-data-dir` 指定独立目录

### 导入对话框未出现
- 原因：可能有弹窗/Toast 遮挡
- 解决：`browser_snapshot` 检查页面状态，关闭任何弹窗后重试

### 分享对话框布局变化
- 原因：Google 更新了 UI
- 解决：使用 `browser_snapshot` 重新分析页面结构，根据 accessibility 标签而非位置定位
