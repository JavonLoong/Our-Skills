#!/usr/bin/env python3
"""
预检脚本 (Preflight Check)
在转录开始前检查所有配置：代理、API Key、模型可用性、ffmpeg、音频信息、并发建议。
输出结构化的检查报告，供 AI agent 在对话中展示给用户。

用法:
  python scripts/preflight.py --profile <name> [--audio <path>] [--chunk-jobs <N>]

输出: JSON 格式的检查报告，包含所有检查项和建议。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib import error as urlerror
from urllib import request as urlrequest

# ---------------------------------------------------------------------------
# 复用 transcribe_audio.py 的 profile 加载逻辑
# ---------------------------------------------------------------------------
SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from transcribe_audio import (
    load_profile_store,
    profile_from_store,
    resolve_api_key_candidates,
    resolve_optional_secret,
    SKILL_NAME,
    DEFAULT_CHUNK_SECONDS,
    DEFAULT_OVERLAP_SECONDS,
)


def check_proxy() -> dict:
    """检查代理配置"""
    http_proxy = os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")
    https_proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    no_proxy = os.environ.get("NO_PROXY") or os.environ.get("no_proxy")
    all_proxy = os.environ.get("ALL_PROXY") or os.environ.get("all_proxy")

    configured = bool(http_proxy or https_proxy or all_proxy)
    return {
        "check": "proxy",
        "status": "configured" if configured else "direct",
        "http_proxy": http_proxy or None,
        "https_proxy": https_proxy or None,
        "all_proxy": all_proxy or None,
        "no_proxy": no_proxy or None,
        "note": (
            "代理已配置，API 请求将通过代理转发。"
            if configured
            else "未配置代理，直连 API 端点。如果网络受限，请设置 HTTPS_PROXY 环境变量。"
        ),
    }


def check_api_key(profile_data: dict, profile_name: str) -> dict:
    """检查 API Key 可用性"""
    api_key_env = profile_data.get("api_key_env")
    api_key_direct = profile_data.get("api_key")
    api_key_pool = profile_data.get("api_key_pool", [])
    api_key_env_pool = profile_data.get("api_key_env_pool", [])

    # 统计可用 key 数量
    available_keys = 0
    missing_envs = []

    if api_key_direct:
        available_keys += 1
    if api_key_env:
        val = os.environ.get(api_key_env)
        if val:
            available_keys += 1
        else:
            missing_envs.append(api_key_env)

    for k in api_key_pool:
        if k:
            available_keys += 1
    for env_name in api_key_env_pool:
        val = os.environ.get(env_name)
        if val:
            available_keys += 1
        else:
            missing_envs.append(env_name)

    if available_keys == 0:
        status = "FAIL"
        note = f"没有可用的 API Key！"
        if missing_envs:
            note += f" 环境变量未设置: {', '.join(missing_envs)}"
        note += f" 请通过 `$env:{api_key_env or 'YOUR_KEY_ENV'} = 'your-key'` 设置。"
    elif missing_envs:
        status = "WARN"
        note = f"有 {available_keys} 个可用 key，但以下环境变量未设置: {', '.join(missing_envs)}"
    else:
        status = "OK"
        note = f"有 {available_keys} 个可用 API Key。"

    return {
        "check": "api_key",
        "status": status,
        "available_keys": available_keys,
        "missing_env_vars": missing_envs,
        "note": note,
    }


def check_model(profile_data: dict, api_key: str | None) -> dict:
    """检查模型是否可访问"""
    provider_kind = profile_data.get("provider_kind", "openai_compatible")
    model = profile_data.get("model", "unknown")
    endpoint = profile_data.get("endpoint", "")

    if provider_kind != "gemini":
        return {
            "check": "model",
            "status": "SKIP",
            "model": model,
            "provider_kind": provider_kind,
            "note": f"非 Gemini provider，跳过模型可用性检查。模型: {model}",
        }

    if not api_key:
        return {
            "check": "model",
            "status": "FAIL",
            "model": model,
            "note": "无法检查模型：API Key 不可用。",
        }

    # 尝试列出模型
    base_url = endpoint.rstrip("/")
    try:
        req = urlrequest.Request(
            f"{base_url}/v1beta/models?key={api_key}",
            headers={"User-Agent": "preflight-check/1.0"},
        )
        with urlrequest.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            available_models = [m["name"] for m in data.get("models", [])]

            if model in available_models:
                return {
                    "check": "model",
                    "status": "OK",
                    "model": model,
                    "note": f"模型 {model} 可用。",
                }
            else:
                # 找相似模型
                similar = [m for m in available_models if "flash" in m.lower()][:5]
                return {
                    "check": "model",
                    "status": "FAIL",
                    "model": model,
                    "available_similar": similar,
                    "note": f"模型 {model} 不存在！相似模型: {', '.join(similar[:3])}",
                }
    except urlerror.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:200]
        return {
            "check": "model",
            "status": "FAIL",
            "model": model,
            "error": f"HTTP {exc.code}: {detail}",
            "note": f"无法连接 API 端点 (HTTP {exc.code})。请检查网络/代理设置。",
        }
    except Exception as exc:
        return {
            "check": "model",
            "status": "FAIL",
            "model": model,
            "error": str(exc),
            "note": f"无法连接 API 端点: {exc}。请检查网络/代理设置。",
        }


def check_ffmpeg() -> dict:
    """检查 ffmpeg 可用性"""
    # 1. 系统 PATH
    which_result = shutil.which("ffmpeg")
    if which_result:
        version = _get_ffmpeg_version(which_result)
        return {
            "check": "ffmpeg",
            "status": "OK",
            "source": "system",
            "path": which_result,
            "version": version,
            "note": f"ffmpeg 可用 (系统 PATH): {which_result}",
        }

    # 2. imageio-ffmpeg fallback
    try:
        import imageio_ffmpeg
        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        if bundled and Path(bundled).exists():
            version = _get_ffmpeg_version(bundled)
            return {
                "check": "ffmpeg",
                "status": "OK",
                "source": "imageio-ffmpeg",
                "path": bundled,
                "version": version,
                "note": f"ffmpeg 可用 (imageio-ffmpeg 捆绑): {bundled}",
            }
    except ImportError:
        pass
    except Exception:
        pass

    return {
        "check": "ffmpeg",
        "status": "FAIL",
        "note": "ffmpeg 不可用！无法分块长录音。请安装 ffmpeg 或 `pip install imageio-ffmpeg`。",
    }


def _get_ffmpeg_version(path: str) -> str | None:
    try:
        result = subprocess.run(
            [path, "-version"],
            capture_output=True, text=True, errors="replace", timeout=5,
        )
        first_line = result.stdout.split("\n")[0] if result.stdout else ""
        return first_line.strip() or None
    except Exception:
        return None


def check_audio(audio_path: str | None, ffmpeg_path: str | None) -> dict | None:
    """检查音频文件信息"""
    if not audio_path:
        return None

    path = Path(audio_path).expanduser().resolve()
    if not path.exists():
        return {
            "check": "audio",
            "status": "FAIL",
            "path": str(path),
            "note": f"音频文件不存在: {path}",
        }

    size_mb = path.stat().st_size / (1024 * 1024)
    duration = _probe_duration(path, ffmpeg_path)

    result = {
        "check": "audio",
        "status": "OK",
        "path": str(path),
        "filename": path.name,
        "size_mb": round(size_mb, 1),
        "duration_seconds": duration,
        "duration_human": _fmt_duration(duration) if duration else "未知",
    }

    if duration:
        chunk_seconds = DEFAULT_CHUNK_SECONDS
        overlap = DEFAULT_OVERLAP_SECONDS
        chunk_count = _count_chunks(duration, chunk_seconds, overlap)
        result["chunk_count"] = chunk_count
        result["chunk_seconds"] = chunk_seconds
        result["overlap_seconds"] = overlap
        result["api_calls"] = chunk_count * 3  # upload + generate + delete
        result["note"] = (
            f"{path.name}: {result['duration_human']}, {size_mb:.1f}MB, "
            f"将分为 {chunk_count} 个 chunk (每个 {chunk_seconds}s, 重叠 {overlap}s)"
        )
    else:
        result["note"] = f"{path.name}: {size_mb:.1f}MB (无法探测时长，ffmpeg 不可用？)"

    return result


def check_voiceprints() -> dict:
    """检查声纹注册库"""
    try:
        sys.path.insert(0, str(SCRIPT_DIR))
        from speaker_engine import load_voiceprint_store, voiceprints_path
        vp_path = voiceprints_path()
        store = load_voiceprint_store()
        speakers = store.get("speakers", {})
        count = len(speakers)
        names = list(speakers.keys())

        if count == 0:
            return {
                "check": "voiceprints",
                "status": "INFO",
                "count": 0,
                "path": str(vp_path),
                "note": (
                    "未注册任何说话人声纹。转写将使用匿名标签 (Speaker 1, 2...)。"
                    "如需识别说话人身份，请先执行: py -3 scripts/transcribe_audio.py speaker enroll \"姓名\" 样本.wav"
                ),
            }
        return {
            "check": "voiceprints",
            "status": "OK",
            "count": count,
            "speakers": names,
            "path": str(vp_path),
            "note": f"已注册 {count} 位说话人: {', '.join(names)}。转写后将自动匹配身份。",
        }
    except Exception as exc:
        return {
            "check": "voiceprints",
            "status": "SKIP",
            "note": f"声纹库检查跳过 (speechbrain 未安装或加载失败: {exc})。",
        }


def _probe_duration(path: Path, ffmpeg_path: str | None) -> float | None:
    # 先用 ffprobe
    for probe in ["ffprobe", ffmpeg_path and str(Path(ffmpeg_path).with_name("ffprobe"))]:
        if probe and shutil.which(probe):
            try:
                result = subprocess.run(
                    [probe, "-v", "error", "-show_entries", "format=duration",
                     "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                    capture_output=True, text=True, errors="replace", timeout=15,
                )
                if result.returncode == 0:
                    return float(result.stdout.strip())
            except Exception:
                pass

    # 用 ffmpeg -i
    if ffmpeg_path:
        try:
            result = subprocess.run(
                [ffmpeg_path, "-hide_banner", "-i", str(path)],
                capture_output=True, text=True, errors="replace", timeout=15,
            )
            m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", result.stderr)
            if m:
                return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
        except Exception:
            pass

    return None


def _count_chunks(duration: float, chunk_seconds: int, overlap: float) -> int:
    count = 0
    start = 0.0
    while start < duration:
        end = min(duration, start + chunk_seconds)
        count += 1
        if end >= duration:
            break
        start = max(0.0, end - overlap)
    return count


def _fmt_duration(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    if h > 0:
        return f"{h}小时{m}分{s}秒"
    elif m > 0:
        return f"{m}分{s}秒"
    else:
        return f"{s}秒"


def recommend_chunk_jobs(available_keys: int, chunk_count: int | None) -> dict:
    """推荐并发数"""
    if chunk_count is None or chunk_count <= 1:
        return {
            "check": "concurrency",
            "recommended_chunk_jobs": 1,
            "max_safe_jobs": 1,
            "note": "单 chunk 无需并发。",
        }

    # Gemini 免费 tier 的 RPM 限制通常是 15-60 RPM
    # 每个 chunk 需要 3 次 API 调用（upload + generate + delete），每次约 30-90秒
    # 安全并发数 = min(available_keys * 3, chunk_count, 8)
    if available_keys == 0:
        return {
            "check": "concurrency",
            "available_keys": 0,
            "chunk_count": chunk_count,
            "recommended_chunk_jobs": 0,
            "max_safe_jobs": 0,
            "estimated_serial_minutes": None,
            "estimated_parallel_minutes": None,
            "note": "无法推荐并发: 没有可用的 API Key。请先设置 API Key。",
        }

    max_safe = min(available_keys * 4, chunk_count, 8)
    recommended = max(1, min(max_safe, 6))  # 推荐不超过 6，至少 1

    estimated_serial_min = chunk_count * 1.5  # 估算每 chunk 1.5 分钟
    estimated_parallel_min = chunk_count * 1.5 / recommended

    return {
        "check": "concurrency",
        "available_keys": available_keys,
        "chunk_count": chunk_count,
        "recommended_chunk_jobs": recommended,
        "max_safe_jobs": max_safe,
        "estimated_serial_minutes": round(estimated_serial_min, 1),
        "estimated_parallel_minutes": round(estimated_parallel_min, 1),
        "note": (
            f"建议并发: --chunk-jobs {recommended} "
            f"(预计 {estimated_parallel_min:.0f} 分钟, "
            f"串行需 {estimated_serial_min:.0f} 分钟)"
        ),
    }


def run_preflight(profile_name: str | None, audio_path: str | None, chunk_jobs: int | None) -> dict:
    """运行完整预检"""
    report = {"preflight": True, "checks": []}

    # 1. 检查 profile
    store = load_profile_store()
    selected = profile_name or store.get("default_profile")
    if not selected:
        report["checks"].append({
            "check": "profile",
            "status": "FAIL",
            "note": "没有选择 profile。请先用 `profile add` 创建。",
        })
        report["ready"] = False
        return report

    profiles = store.get("profiles", {})
    if selected not in profiles:
        available = list(profiles.keys())
        report["checks"].append({
            "check": "profile",
            "status": "FAIL",
            "note": f"Profile '{selected}' 不存在。可用的 profiles: {available}",
        })
        report["ready"] = False
        return report

    profile_data = profiles[selected]
    report["profile_name"] = selected
    report["checks"].append({
        "check": "profile",
        "status": "OK",
        "name": selected,
        "provider_kind": profile_data.get("provider_kind"),
        "model": profile_data.get("model"),
        "speaker_backend": profile_data.get("speaker_backend"),
        "note": (
            f"Profile: {selected} | "
            f"Provider: {profile_data.get('provider_kind')} | "
            f"Model: {profile_data.get('model')} | "
            f"Speaker: {profile_data.get('speaker_backend')}"
        ),
    })

    # 2. 代理检查
    report["checks"].append(check_proxy())

    # 3. API Key 检查
    key_result = check_api_key(profile_data, selected)
    report["checks"].append(key_result)

    # 4. 模型可用性检查 (需要一个可用的 key)
    first_key = None
    if key_result["available_keys"] > 0:
        # Try all sources: direct key → env var → pool → env pool
        direct = profile_data.get("api_key")
        if direct:
            first_key = direct
        if not first_key:
            env = profile_data.get("api_key_env")
            if env:
                first_key = os.environ.get(env)
        if not first_key:
            for k in profile_data.get("api_key_pool", []):
                if k:
                    first_key = k
                    break
        if not first_key:
            for ek in profile_data.get("api_key_env_pool", []):
                first_key = os.environ.get(ek)
                if first_key:
                    break

    report["checks"].append(check_model(profile_data, first_key))

    # 5. ffmpeg 检查
    ffmpeg_result = check_ffmpeg()
    report["checks"].append(ffmpeg_result)

    ffmpeg_path = ffmpeg_result.get("path")

    # 6. 音频文件检查
    audio_result = check_audio(audio_path, ffmpeg_path)
    if audio_result:
        report["checks"].append(audio_result)

    # 7. 并发建议
    chunk_count = audio_result.get("chunk_count") if audio_result else None
    concurrency = recommend_chunk_jobs(key_result["available_keys"], chunk_count)
    if chunk_jobs is not None:
        concurrency["user_requested"] = chunk_jobs
        if chunk_jobs > concurrency["max_safe_jobs"]:
            concurrency["note"] += f" ⚠️ 用户请求 {chunk_jobs} 路并发，超过安全上限 {concurrency['max_safe_jobs']}。"
    report["checks"].append(concurrency)

    # 8. 声纹库检查
    report["checks"].append(check_voiceprints())

    # 9. 汇总
    fails = [c for c in report["checks"] if c.get("status") == "FAIL"]
    warns = [c for c in report["checks"] if c.get("status") == "WARN"]
    report["ready"] = len(fails) == 0
    report["fail_count"] = len(fails)
    report["warn_count"] = len(warns)

    return report


def format_report(report: dict) -> str:
    """格式化为人类可读的报告"""
    lines = []
    lines.append("=" * 60)
    lines.append("转录预检报告 (Preflight Check)")
    lines.append("=" * 60)

    for c in report.get("checks", []):
        status = c.get("status", "?")
        icon = {"OK": "✅", "WARN": "⚠️", "FAIL": "❌", "SKIP": "⏭️", "configured": "✅", "direct": "ℹ️"}.get(status, "❓")
        check_name = c.get("check", "unknown")
        note = c.get("note", "")
        lines.append(f"\n{icon} [{check_name.upper()}] {note}")

    lines.append("\n" + "-" * 60)
    if report.get("ready"):
        lines.append("✅ 所有检查通过，可以开始转录。")
    else:
        lines.append(f"❌ 有 {report.get('fail_count', 0)} 个检查失败，请修复后再启动。")
    if report.get("warn_count", 0) > 0:
        lines.append(f"⚠️ 有 {report['warn_count']} 个警告，建议关注。")

    lines.append("=" * 60)
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="转录预检：检查代理、API、模型、ffmpeg、并发配置")
    parser.add_argument("--profile", help="Profile name")
    parser.add_argument("--audio", help="Audio file path to analyze")
    parser.add_argument("--chunk-jobs", type=int, help="Requested concurrency")
    parser.add_argument("--json", action="store_true", help="Output as JSON instead of formatted text")
    args = parser.parse_args()

    report = run_preflight(args.profile, args.audio, args.chunk_jobs)

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(format_report(report))

    sys.exit(0 if report.get("ready") else 1)


if __name__ == "__main__":
    main()
