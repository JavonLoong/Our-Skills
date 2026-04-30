---
name: transcribing-long-audio
description: Transcribe long audio or video recordings into speaker-labeled TXT and JSON files using saved provider profiles, chunked uploads, and either provider-native diarization or pyannote alignment. Supports voiceprint-based speaker identification to replace anonymous labels (Speaker 1, 2...) with real names via SpeechBrain ECAPA-TDNN embeddings. Use when Codex is given interviews, meetings, calls, podcasts, lectures, voice notes, or screen recordings and must preserve timestamps, distinguish speakers, reuse configurable endpoint URL, API key, and model settings, and handle media that exceeds a model's single-request limit.
---

# Transcribing Long Audio

## Overview

Use this skill when a user provides a recording and wants a durable transcript file, not a best-effort chat reply. The bundled script saves reusable provider profiles, slices long media into overlapping chunks, requests timestamped transcription, aligns speakers, and writes `.txt` plus `.json`.

## ⚠️ Mandatory Pre-flight Check (MUST DO FIRST)

**Before running ANY transcription**, you MUST run the pre-flight check script and present results to the user. **Never skip this step.**

### Step 1: Run Pre-flight Check

```bash
# 设置 PYTHONUNBUFFERED 确保输出不被缓冲（Windows 环境必须）
# 对于 PowerShell:
$env:PYTHONUNBUFFERED = "1"

# 运行预检（替换 profile 名和音频路径）
python scripts/preflight.py --profile <profile_name> --audio <audio_file_path>
```

The script checks **6 items** in order:

1. **Profile** — 是否存在、provider/model/speaker_backend 配置
2. **Proxy** — HTTP_PROXY / HTTPS_PROXY / ALL_PROXY 环境变量
3. **API Key** — 所有配置的 key 是否可用，缺失哪些环境变量
4. **Model** — 向 API 端点发请求验证模型是否存在
5. **FFmpeg** — 系统 PATH 或 imageio-ffmpeg 是否可用
6. **Audio** — 文件大小、时长、预计 chunk 数
7. **Concurrency** — 基于 key 数量和 chunk 数推荐并发数

### Step 2: Present Results to User

After running the pre-flight check, you MUST:
1. **Show the report** to the user in a readable format
2. **Highlight any FAIL or WARN items** and explain how to fix them
3. **Present the recommended concurrency** and ask the user if they want to adjust
4. **Wait for user confirmation** before proceeding to transcription

Example dialogue:
```
AI: 预检完成，以下是检查结果：
    ✅ Profile: gemini-3-flash (Gemini, provider diarization)
    ℹ️ 代理: 未配置（直连）
    ✅ API Key: 1 个可用
    ✅ 模型: models/gemini-3-flash-preview 可用
    ✅ FFmpeg: imageio-ffmpeg 捆绑版
    ✅ 音频: meeting.m4a, 2小时15分, 27个chunk
    💡 建议并发: --chunk-jobs 6 (预计 10 分钟)

    是否使用以上配置开始转录？你也可以调整并发数。
```

### Step 3: Fix Issues Before Proceeding

- **API Key 未设置**: Help the user set the environment variable:
  ```powershell
  $env:MY_GEMINI_API_KEY = "user's-api-key"
  ```
- **Model 不存在**: Show available models from the pre-flight report and help the user update the profile
- **FFmpeg 不可用**: Install via `pip install imageio-ffmpeg`
- **Proxy 需要**: Help set `$env:HTTPS_PROXY = "http://proxy:port"`

## Workflow

### After Pre-flight Passes

1. Read [provider-profiles.md](references/provider-profiles.md) if the provider contract, diarization backend, or dependency setup is unclear.
2. Save a reusable profile with `scripts/transcribe_audio.py profile add ...` (if not already saved).
3. **Always set `PYTHONUNBUFFERED=1`** before running transcription to ensure real-time progress output:
   ```powershell
   $env:PYTHONUNBUFFERED = "1"
   ```
4. Run transcription with explicitly specified `--chunk-jobs` (use the pre-flight recommendation or user's choice):
   ```bash
   python -u scripts/transcribe_audio.py transcribe <audio_file> \
     --profile <profile> \
     --chunk-jobs <N> \
     --output <output_path> \
     --overwrite
   ```
5. Return the generated `.txt` file to the user. Keep the `.json` file for auditing.

### Provider Selection

- Use `provider_kind=gemini` when the provider is Google Gemini and the endpoint is the Gemini API base URL. This path uses the Files API plus `generateContent`, asks Gemini to return structured speaker-labeled utterances, and auto-chunks long media when `ffmpeg` is available.
- Gemini uploads the whole file only when it fits in one chunk. Longer recordings are sliced with overlap, merged back into one transcript, and can use `--chunk-jobs N` for per-file concurrency.
- Prefer `speaker_backend=provider` when the endpoint already returns speaker-labeled utterances and keeps speaker IDs stable.
- Prefer `speaker_backend=pyannote` when the endpoint only returns timestamps. This is the best path for long, multi-speaker recordings because the diarization pass is global while transcription stays chunked.
- Use `speaker_backend=none` only for explicitly single-speaker audio or when diarization is unavailable and the user accepts unlabeled output.

### Chunking Rules

- Let the script chunk the file. Do not manually split audio unless debugging a provider-specific failure.
- Keep overlap between `2` and `5` seconds. Larger overlap increases duplicate cleanup work without improving recall much.
- For long recordings (>1 hour), always use `--chunk-jobs` >= 2 to avoid excessive wait times.

## Commands

下面示例改成单行命令，直接适用于 PowerShell；如果系统里的 `python` 指向 Windows Store stub，请改用 `py -3`。如果当前环境里的 `python` 可直接用，也可以等价替换。

```powershell
py -3 scripts/preflight.py --profile gemini-audio --audio .\meeting.m4a

py -3 scripts/transcribe_audio.py profile add openai-like --endpoint https://example.com/v1/audio/transcriptions --model your-model-id --api-key-env OPENAI_API_KEY --speaker-backend pyannote

py -3 scripts/transcribe_audio.py transcribe path/to/audio.mp3 --profile openai-like --output path/to/audio.speaker.txt

py -3 scripts/transcribe_audio.py profile add gemini-audio --provider-kind gemini --endpoint https://generativelanguage.googleapis.com --model models/gemini-2.5-flash --api-key-env GEMINI_API_KEY --speaker-backend provider

py -3 scripts/transcribe_audio.py profile add-key gemini-audio --api-key-env GEMINI_API_KEY_2

py -3 scripts/transcribe_audio.py profile list

py -3 scripts/transcribe_audio.py profile show gemini-audio

py -3 scripts/transcribe_audio.py transcribe-many a.m4a b.m4a c.m4a --profile gemini-audio --output-dir .\transcripts --jobs 2

py -3 scripts/transcribe_audio.py transcribe .\meeting.m4a --profile gemini-audio --chunk-jobs 6 --output .\meeting.gemini.speaker.txt --overwrite
```

The Gemini provider path was smoke-tested in this repo with `models/gemini-2.5-flash` and `speaker_backend=provider`.

## Stability Rules

- **Always use `PYTHONUNBUFFERED=1`** (or `python -u`) on Windows. Without this, the script's progress output is delayed by the buffer and appears to hang.
- **Always specify `--chunk-jobs`** explicitly. Without it, the script defaults to 1 (serial) when only 1 API key is available, even though single-key concurrency of 4-6 is usually safe for Gemini.
- **Monitor the command output** during long transcriptions. If progress stalls for more than 5 minutes on a single chunk, the API may be rate-limiting. Reduce `--chunk-jobs`.
- **Use `--overwrite`** when re-running to avoid "Output already exists" errors.

## Accuracy Rules

- Prefer providers that can return `verbose_json` with `word` timestamps.
- If provider-native diarization resets speakers at every chunk, switch to `pyannote`.
- Temporary chunk files now keep codec, extension, and MIME aligned: `.flac` chunks are real FLAC, and `.ogg` / `.opus` chunks are real OGG/Opus.
- If `pyannote.audio` is needed, use a Python 3.10 or 3.11 environment even if the host `python` is newer.
- If system `ffmpeg` is missing, the script will try the bundled binary from `imageio-ffmpeg` before failing.
- Always deliver a file on disk. Do not leave the result only in terminal output.
- Do not enable more aggressive Gemini reasoning shortcuts just to reduce latency unless they have been benchmarked on the same audio domain. Faster is not acceptable if timestamps or transcript fidelity drift.
- When the user asks for maximum accuracy, keep the intermediate `.json` and inspect boundary chunks for duplicate or truncated lines before handing off the final `.txt`.

## Speaker Identification (声纹识别)

By default, transcriptions use anonymous speaker labels (Speaker 1, Speaker 2, ...). The speaker identification system replaces these with real names by matching voice embeddings against a pre-enrolled voiceprint database.

### How It Works (Three-Tier Architecture)

1. **Tier 1 — Voiceprint Enrollment (offline)**: Users provide 10-30 seconds of clean audio per speaker. SpeechBrain's ECAPA-TDNN model extracts a 192-dimensional voice embedding, stored in `config/voiceprints.json`.

2. **Tier 2 — Post-Transcription Matching (automatic)**: After diarization completes (with anonymous labels), the system extracts voice embeddings from representative segments of each anonymous speaker, then matches them against the enrolled database using cosine similarity + Hungarian optimal assignment. Labels are replaced where confidence exceeds the threshold.

3. **Tier 3 — Gemini Prompt Enhancement (automatic)**: When using `speaker_backend=provider`, enrolled speaker names and descriptions are injected into the Gemini prompt as hints, improving the chance that Gemini outputs real names directly.

### Prerequisites

```bash
# Install SpeechBrain (pulls in torch, torchaudio, numpy, scipy)
pip install speechbrain torchaudio
```

The speaker identification system is **fully optional**. If SpeechBrain is not installed, the transcription flow works exactly as before with anonymous labels — zero degradation.

### Step 1: Enroll Speakers

```powershell
# Enroll with one audio sample
py -3 scripts/transcribe_audio.py speaker enroll "张三" .\samples\张三_sample.wav

# Enroll with description (helps Tier 3 Gemini hints)
py -3 scripts/transcribe_audio.py speaker enroll "张三" .\samples\张三.wav --notes "男性，声音低沉，普通话"

# Enroll with multiple samples (averaged embeddings → more accurate)
py -3 scripts/transcribe_audio.py speaker enroll "张三" .\s1.wav .\s2.wav .\s3.wav

# Additional samples for an already-enrolled speaker (weighted merge)
py -3 scripts/transcribe_audio.py speaker enroll "张三" .\s4.wav
```

**Enrollment tips:**
- Use **clean, single-speaker audio** — no background noise, no other voices
- **10-30 seconds** is the sweet spot. Less than 5 seconds reduces accuracy.
- Multiple samples from different sessions/microphones improve robustness.
- Re-enrollment for an existing speaker adds to (not replaces) the voiceprint.

### Step 2: Manage Speakers

```powershell
# List all enrolled speakers
py -3 scripts/transcribe_audio.py speaker list

# Remove a speaker
py -3 scripts/transcribe_audio.py speaker remove "张三"

# Verify if two audio files are the same speaker (debugging tool)
py -3 scripts/transcribe_audio.py speaker verify .\clip_a.wav .\clip_b.wav
```

### Step 3: Transcribe With Identification

No extra flags needed — if `voiceprints.json` has enrolled speakers, identification runs automatically after transcription:

```powershell
py -3 scripts/transcribe_audio.py transcribe .\meeting.m4a --profile gemini-3-flash --chunk-jobs 6 --overwrite
```

**Output changes:**
```
# Without enrollment (anonymous):
[00:01:23 - 00:01:45] Speaker 1: 今天我们来讨论一下...

# With enrollment (identified):
[00:01:23 - 00:01:45] 张三 [0.87]: 今天我们来讨论一下...
```

The `[0.87]` is the confidence score (cosine similarity). Unmatched speakers keep their anonymous labels.

### Configuration Options

| Flag | Default | Description |
|------|---------|-------------|
| `--speaker-threshold` | `0.70` | Cosine similarity threshold for matching. Higher = fewer false positives but more missed identifications. |
| `--voiceprints` | auto-detect | Custom path to voiceprints.json. By default, uses `config/voiceprints.json`. |

### Threshold Guidelines

| Threshold | Use Case |
|-----------|----------|
| `0.60` | 2-person conversations, tolerant of errors |
| **`0.70`** | **General use (3-6 speakers, recommended)** |
| `0.80` | High-confidence only, prefers "unknown" over wrong match |
| `0.85` | Forensic / verification grade |

## Known Limitations (Long Recordings)

> These are documented issues discovered through empirical testing on 3+ hour recordings. They affect output quality but do not crash the script.

1. **Timestamp drift**: The `enforce_monotonic_starts` algorithm causes cumulative timestamp offset. On a 3.5-hour recording, the drift can reach +160 seconds by the end.
2. **Speaker remapping**: When the overlap region between chunks is silent, the speaker remapping algorithm falls back to random assignment, causing speaker identity swaps.
3. **Text duplication**: At chunk boundaries, the overlap dedup logic only checks timestamps, not text content. Identical utterances may appear twice.
4. **Coverage gaps**: Approximately 10-15% of time may be uncovered, especially during silent periods or when Gemini's timestamps are imprecise.
5. **Speaker identification accuracy**: Phone-quality audio (narrow band 300-3400Hz) reduces voiceprint matching accuracy. Enroll with similar audio quality as the target recordings. Overlapping speech segments are skipped during identification.

## Resources

- Preflight check: [scripts/preflight.py](scripts/preflight.py)
- Main script: [scripts/transcribe_audio.py](scripts/transcribe_audio.py)
- Speaker engine: [scripts/speaker_engine.py](scripts/speaker_engine.py)
- Voiceprint store: [config/voiceprints.json](config/voiceprints.json)
- JSON-to-TXT converter: [scripts/json_to_txt.py](scripts/json_to_txt.py)
- Provider and dependency reference: [references/provider-profiles.md](references/provider-profiles.md)
