# -*- coding: utf-8 -*-
"""
wechat_capture.ai_provider — AI API 集成模块

支持 Gemini/OpenAI 兼容 API，用于语音转写和图片描述。
使用 concurrent.futures 实现并行处理。
"""
import base64
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"


def _first_env(*names):
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    return None


def resolve_api_settings(api_key=None, base_url=None, model=None):
    """优先使用显式参数，其次回退到环境变量。"""
    resolved_key = (
        api_key
        or _first_env("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY")
    )
    resolved_base_url = base_url or _first_env(
        "OPENAI_BASE_URL",
        "WECHAT_CAPTURE_API_BASE_URL",
    )

    if model:
        resolved_model = model
    elif resolved_key and resolved_key.startswith("AIza"):
        resolved_model = _first_env("GEMINI_MODEL", "GOOGLE_MODEL") or DEFAULT_GEMINI_MODEL
    else:
        resolved_model = _first_env("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL

    return resolved_key, resolved_base_url, resolved_model


def _create_client(api_key, base_url=None, model=None):
    """创建 AI 客户端，自动检测 API 类型"""
    api_key, base_url, model = resolve_api_settings(api_key, base_url, model)

    # 方案1: Google 原生 SDK（key 以 AIza 开头）
    if api_key and api_key.startswith("AIza"):
        try:
            from google import genai
            client = genai.Client(api_key=api_key)
            return ("google", client, model)
        except ImportError:
            return (None, None, None)

    # 方案2: OpenAI 兼容 API（sk- 开头，代理服务）
    if api_key:
        try:
            from openai import OpenAI
            base = base_url or "https://api.openai.com/v1"
            client = OpenAI(api_key=api_key, base_url=base)
            return ("openai", client, model)
        except ImportError:
            pass

    return (None, None, None)


def transcribe_audio(wav_path, api_key, base_url=None, model=None):
    """使用 AI API 转写音频文件，返回文字或 None"""
    if not os.path.exists(wav_path):
        return None

    backend, client, model_name = _create_client(api_key, base_url, model)
    if not client:
        return None

    with open(wav_path, 'rb') as f:
        audio_bytes = f.read()
    b64_audio = base64.b64encode(audio_bytes).decode('ascii')

    if backend == "google":
        try:
            from google.genai import types
            response = client.models.generate_content(
                model=model_name,
                contents=[
                    "请将这段中文语音转写为文字，只输出转写内容，不要添加任何额外说明。",
                    types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav"),
                ],
            )
            return response.text.strip() if response.text else None
        except Exception:
            return None

    if backend == "openai":
        try:
            response = client.chat.completions.create(
                model=model_name,
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "请将这段中文语音转写为文字，只输出转写内容，不要添加任何额外说明。"},
                        {"type": "input_audio", "input_audio": {
                            "data": b64_audio, "format": "wav"
                        }},
                    ],
                }],
                max_tokens=500,
            )
            return response.choices[0].message.content.strip()
        except Exception:
            # 部分代理不支持 input_audio，回退
            return None

    return None


def describe_image(image_path, api_key, base_url=None, model=None):
    """使用 AI API 描述图片内容，返回文字或 None"""
    if not os.path.exists(image_path):
        return None

    backend, client, model_name = _create_client(api_key, base_url, model)
    if not client:
        return None

    with open(image_path, 'rb') as f:
        img_bytes = f.read()
    b64_img = base64.b64encode(img_bytes).decode('ascii')

    ext = os.path.splitext(image_path)[1].lower()
    mime_map = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
                '.gif': 'image/gif', '.webp': 'image/webp', '.bmp': 'image/bmp'}
    mime = mime_map.get(ext, 'image/jpeg')

    if backend == "google":
        try:
            from google.genai import types
            response = client.models.generate_content(
                model=model_name,
                contents=[
                    "简要描述这张图片的内容（一句话，中文）。",
                    types.Part.from_bytes(data=img_bytes, mime_type=mime),
                ],
            )
            return response.text.strip() if response.text else None
        except Exception:
            return None

    if backend == "openai":
        try:
            response = client.chat.completions.create(
                model=model_name,
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "简要描述这张图片的内容（一句话，中文）。"},
                        {"type": "image_url", "image_url": {
                            "url": f"data:{mime};base64,{b64_img}"
                        }},
                    ],
                }],
                max_tokens=200,
            )
            return response.choices[0].message.content.strip()
        except Exception:
            return None

    return None


def batch_process(items, process_fn, max_workers=4):
    """并行批量处理，返回 {key: result} 字典"""
    results = {}
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {}
        for key, args in items:
            future = executor.submit(process_fn, *args)
            future_map[future] = key
        for future in as_completed(future_map):
            key = future_map[future]
            try:
                results[key] = future.result()
            except Exception:
                results[key] = None
    return results
