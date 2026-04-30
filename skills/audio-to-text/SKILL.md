---
name: audio-to-text
description: >
  语音转文字及声纹分离（Diarization）技能包。
  基于协作者反馈，本技能主推“人类使用一体化桌面端/网页端 GUI”提取高精逐字稿（方案三），
  将转录后的文本按标准格式存盘，以便无缝衔接 `event-analysis` 逐字稿分析技能。
  （内置也保留了极客向的 Python 本地引擎方案供高级用户使用）。
---

# 语音转文字与声纹分离技能包 (v2.0 桌面端优选版)

## 一、方案三：一体化 GUI 工具推荐 (极力推荐)

鉴于本地部署 WhisperX + 声纹分离所需的算力极大（需 N 卡）、环境配置极高（CUDA, FFmpeg, HF Token），我们改为**人机协同**方式。
请协作者（人类）使用以下支持**声纹区分（谁在哪一秒说了什么）**的一体化零代码工具，转出文本后再交由 AI 系统分析：

### 🏆 推荐工具榜单

1. **Memo AI (纯本地 / 极客首选)**
   - **下载**: https://memo.ac/
   - **优势**: 封装得极其完美的桌面端软件，内置 Whisper 离线模型，自带极其友好的可视化界面，完全符合 Github 开源精神，支持导出多种格式。
   - **操作**: 把音频拖进去 → 等待转录 → 导出带有说话人和时间戳的 TXT。

2. **通义听悟 / 飞书妙记 (在线极速版 / 办公标配)**
   - **下载**: 网页端直接搜索
   - **优势**: 几秒钟就能准确转录一小时录音，中文语境下声纹分离最强，不要钱，不用吃电脑显卡。
   - **操作**: 上传音频 → 导出带说话人的 `.txt` 或 `.docx`。

3. **剪映专业版 (跨界神器)**
   - **下载**: 字节跳动官网
   - **优势**: 大多数人电脑里都有。将音频拖入轨道 → 识别字幕（支持识别说话人） → 导出文稿。

---

## 二、与 AI 分析系统的联动 (SOP)

当协作者通过上述工具拿到 `.txt` 转录稿后，触发后续全自动分析的流程如下：

1. **命名规范**：将导出的文本重命名为 `[日期]_音频名.txt`（例如 `戴子皓与一号投资人9.5.txt`）。
2. **存档位置**：手动或让 AI 帮你将该文件放入项目目录：`背景材料/逐字稿/原始逐字稿/`。
3. **格式自白**：确保文本里面长这样（带名字和时间戳）：
   ```text
   说话人1    00:12:03
   这里是说话的内容。
   ```
4. **一键触发分析**：在聊天框对 AI 说：**“用 event-analysis 帮我分析这份逐字稿”**，系统将自动进入多 Agent 对抗分析流水线。

---

## 三、方案一：极客开发者本地引擎 (备选)

如果你依然想让 AI 全自动跑本地显卡，我们在 `scripts/transcribe.py` 中保留了完整的 WhisperX + Pyannote 声纹分离核心代码。
**前置要求**：安装全局 FFmpeg，并执行 `pip install -r requirements.txt`（其中包含 `imageio-ffmpeg` 作为 Windows 下的兜底发现逻辑）。如需 `pyannote` 说话人分离，再额外提供 HuggingFace Read Token；未提供 token 时，脚本会自动降级为纯转写。
脚本输出与上文示例保持一致，时间戳统一为 `HH:MM:SS`；如果 `--audio` 指向不存在的文件，CLI 会以非零状态退出，便于自动化检测失败。可用 `--model tiny` 或 `--model base` 做轻量 smoke test。
Windows PowerShell 示例：

```powershell
py -3 scripts/transcribe.py --audio .\sample.wav --model tiny --output .\sample.txt
py -3 scripts/transcribe.py --audio .\sample.wav --model tiny --hf_token $env:HF_TOKEN --output .\sample.txt
```

执行此方案请直接对 AI 说：“我想跑本地的 audio-to-text Python 脚本”。
