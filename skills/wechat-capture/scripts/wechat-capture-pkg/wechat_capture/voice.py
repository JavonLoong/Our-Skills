# -*- coding: utf-8 -*-
"""
wechat_capture.voice — 语音消息提取与转写模块

从 media_0.db 的 VoiceInfo 表提取 SILK v3 语音数据，
支持保存为 .silk 文件，可选 ASR 转写为文字。

微信语音格式: 0x02 前缀 + #!SILK_V3 + 帧数据
存储位置: 解密后的 message/media_0.db VoiceInfo 表
映射关系: VoiceInfo.local_id = 消息表的 local_id
"""
import io
import os
import sqlite3
import wave


def _find_media_dbs(decrypted_dir):
    """查找所有 media_N.db 文件"""
    msg_dir = os.path.join(decrypted_dir, "message")
    if not os.path.isdir(msg_dir):
        return []
    import re
    return sorted(
        os.path.join(msg_dir, f) for f in os.listdir(msg_dir)
        if re.match(r"media_\d+\.db$", f)
    )


def _strip_wx_prefix(data):
    """去除微信语音的 0x02 前缀"""
    if data and data[0] == 0x02:
        return data[1:]
    return data


def _silk_to_wav(silk_path, wav_path, sample_rate=24000):
    """将 SILK 文件解码为 WAV，返回 True/False"""
    try:
        import pilk
        pilk.silk_to_wav(silk_path, wav_path, rate=sample_rate)
        return os.path.exists(wav_path) and os.path.getsize(wav_path) > 44
    except ImportError:
        pass
    # 备用方案
    try:
        import pysilk
        inp = io.BytesIO(open(silk_path, 'rb').read())
        out = io.BytesIO()
        pysilk.decode(inp, out, sample_rate)
        pcm = out.getvalue()
        if pcm:
            os.makedirs(os.path.dirname(wav_path), exist_ok=True)
            with wave.open(wav_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                wf.writeframes(pcm)
            return True
    except Exception:
        pass
    return False


def _get_duration_ms(silk_path):
    """获取 SILK 文件时长（毫秒）"""
    try:
        import pilk
        return pilk.get_duration(silk_path)
    except Exception:
        # 估算：SILK 约 3.2kbps
        try:
            return int(os.path.getsize(silk_path) / 3.2)
        except Exception:
            return 0


class VoiceResolver:
    """语音消息解析器：提取、解码、可选 ASR 转写"""

    def __init__(self, decrypted_dir, output_dir, asr_fn=None,
                 api_key=None, api_base_url=None, api_model=None):
        """
        Args:
            decrypted_dir: 解密数据库目录
            output_dir: 语音文件输出目录
            asr_fn: 可选 ASR 回调 fn(wav_path) -> str
            api_key: AI API 密钥（用于 Gemini 转写）
            api_base_url: API base URL（代理服务）
            api_model: 模型名
        """
        self.decrypted_dir = decrypted_dir
        self.voice_dir = os.path.join(output_dir, "音频")
        self.asr_fn = asr_fn
        try:
            from .ai_provider import resolve_api_settings

            self.api_key, self.api_base_url, self.api_model = resolve_api_settings(
                api_key, api_base_url, api_model
            )
        except Exception:
            self.api_key = api_key
            self.api_base_url = api_base_url
            self.api_model = api_model
        self._media_dbs = []  # 延迟初始化：含 VoiceInfo 表的 db 路径
        self._cache = {}  # local_id -> result dict
        self._loaded = False
        os.makedirs(self.voice_dir, exist_ok=True)

    def _load_voice_data(self):
        """延迟初始化：扫描哪些 media db 包含 VoiceInfo 表（不加载数据）"""
        if self._loaded:
            return
        self._loaded = True
        self._media_dbs = []
        for db_path in _find_media_dbs(self.decrypted_dir):
            try:
                conn = sqlite3.connect(db_path)
                if conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='VoiceInfo'"
                ).fetchone():
                    self._media_dbs.append(db_path)
                conn.close()
            except Exception:
                pass

    def _fetch_voice(self, local_id):
        """按 local_id 懒加载单条语音数据，避免全量读入内存"""
        for db_path in self._media_dbs:
            try:
                conn = sqlite3.connect(db_path)
                row = conn.execute(
                    "SELECT voice_data FROM VoiceInfo WHERE local_id=? AND voice_data IS NOT NULL",
                    (local_id,),
                ).fetchone()
                conn.close()
                if row and row[0] and len(row[0]) > 10:
                    return row[0]
            except Exception:
                pass
        return None

    def resolve(self, local_id):
        """解析语音消息，返回 dict 或 None
        返回: {silk_path, wav_path?, text?, duration_s}
        """
        if local_id in self._cache:
            return self._cache[local_id]

        self._load_voice_data()
        raw = self._fetch_voice(local_id)
        if not raw:
            self._cache[local_id] = None
            return None

        silk_data = _strip_wx_prefix(raw)
        if not silk_data or silk_data[:9] != b'#!SILK_V3':
            self._cache[local_id] = None
            return None

        # 保存 .silk 文件
        silk_path = os.path.join(self.voice_dir, f"{local_id}.silk")
        with open(silk_path, 'wb') as f:
            f.write(silk_data)

        dur_ms = _get_duration_ms(silk_path)
        result = {
            'silk_path': silk_path,
            'size': len(silk_data),
            'duration_s': round(dur_ms / 1000, 1),
        }

        # SILK → WAV 解码
        wav_path = os.path.join(self.voice_dir, f"{local_id}.wav")
        if _silk_to_wav(silk_path, wav_path):
            result['wav_path'] = wav_path
            # ASR 转写：优先自定义回调，其次 AI API
            text = None
            if self.asr_fn:
                try:
                    text = self.asr_fn(wav_path)
                except Exception:
                    pass
            if not text and self.api_key:
                try:
                    from .ai_provider import transcribe_audio
                    text = transcribe_audio(wav_path, self.api_key,
                                           self.api_base_url, self.api_model)
                except Exception:
                    pass
            if text:
                result['text'] = text

        self._cache[local_id] = result
        return result

    @property
    def stats(self):
        total = sum(1 for v in self._cache.values() if v is not None)
        with_wav = sum(1 for v in self._cache.values() if v and v.get('wav_path'))
        with_text = sum(1 for v in self._cache.values() if v and v.get('text'))
        return {'total': total, 'decoded': with_wav, 'transcribed': with_text}
