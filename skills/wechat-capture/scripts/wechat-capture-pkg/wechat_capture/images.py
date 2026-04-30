# -*- coding: utf-8 -*-
"""
wechat_capture.images — 图片解密与解析模块

从消息 XML 中提取 md5 → 定位 .dat 文件 → 解密为可显示图片。
支持旧版 XOR 和新版 V1/V2 (AES-ECB+XOR) 两种加密格式。
"""
import base64
import glob
import hashlib
import io
import os
import re
import struct


# ─────────────────── .dat 解密 ───────────────────

# 图片格式 magic bytes
_MAGIC = {
    'png': bytes([0x89, 0x50, 0x4E, 0x47]),
    'gif': bytes([0x47, 0x49, 0x46, 0x38]),
    'webp': bytes([0x52, 0x49, 0x46, 0x46]),
    'jpg': bytes([0xFF, 0xD8, 0xFF]),
}

_V2_MAGIC = b'\x07\x08V2\x08\x07'
_V1_MAGIC = b'\x07\x08V1\x08\x07'


def _detect_format(header):
    """检测图片格式"""
    if header[:3] == b'\xFF\xD8\xFF':
        return 'jpg'
    if header[:4] == b'\x89PNG':
        return 'png'
    if header[:3] == b'GIF':
        return 'gif'
    if header[:4] == b'RIFF' and len(header) >= 12 and header[8:12] == b'WEBP':
        return 'webp'
    if header[:2] == b'BM':
        return 'bmp'
    return 'bin'


def _detect_xor_key(data):
    """通过对比文件头和已知图片 magic 自动检测 XOR key"""
    if len(data) < 4 or data[:4] == b'\x07\x08V2' or data[:4] == b'\x07\x08V1':
        return None
    for magic_bytes in _MAGIC.values():
        key = data[0] ^ magic_bytes[0]
        if all((data[i] ^ key) == magic_bytes[i] for i in range(min(len(magic_bytes), len(data)))):
            return key
    return None


def _guess_v2_xor_key(data):
    """从 V2 文件末尾推导 XOR key。

    微信工具链会把推导出的 key 缓存到 config.json；当调用方未显式提供时，
    这里根据常见 JPEG 结束标记 FF D9 做一次本地兜底。
    """
    if len(data) < 2:
        return None
    x, y = data[-2], data[-1]
    xor_key = x ^ 0xFF
    check = y ^ 0xD9
    return xor_key if xor_key == check else None


def _is_valid_image_bytes(image_bytes, fmt):
    """校验图片字节是否完整可读，避免把坏图写进导出结果。"""
    if not image_bytes or not fmt or fmt == 'bin':
        return False

    # JPEG 截断最常见，先做尾标快速校验。
    if fmt == 'jpg' and image_bytes[-2:] != b'\xFF\xD9':
        return False

    try:
        from PIL import Image
        with Image.open(io.BytesIO(image_bytes)) as img:
            img.load()
        return True
    except ImportError:
        # Pillow 是项目依赖；缺失时退化为仅靠文件头判断。
        return True
    except Exception:
        return False


def decrypt_dat(dat_path, aes_key=None, xor_key=None):
    """解密 .dat 文件，返回 (bytes, format) 或 (None, None)"""
    with open(dat_path, 'rb') as f:
        data = f.read()
    if len(data) < 6:
        return None, None

    sig = data[:6]

    # V2/V1 格式 (AES-ECB + XOR)
    if sig in (_V2_MAGIC, _V1_MAGIC):
        try:
            from Crypto.Cipher import AES
            from Crypto.Util import Padding
        except ImportError:
            return None, None
        if sig == _V1_MAGIC:
            aes_key = b'cfcd208495d565ef'
        if not aes_key:
            return None, None
        if isinstance(aes_key, str):
            aes_key = aes_key.encode('ascii')[:16]
        if xor_key is None:
            xor_key = _guess_v2_xor_key(data) or 0x88
        aes_size, xor_size = struct.unpack_from('<LL', data, 6)
        aligned = aes_size - ~(~aes_size % 16)
        offset = 15
        if offset + aligned > len(data):
            return None, None
        try:
            cipher = AES.new(aes_key[:16], AES.MODE_ECB)
            dec_aes = Padding.unpad(cipher.decrypt(data[offset:offset + aligned]), 16)
        except (ValueError, KeyError):
            return None, None
        offset += aligned
        raw_end = len(data) - xor_size
        raw = data[offset:raw_end] if offset < raw_end else b''
        xor_part = bytes(b ^ xor_key for b in data[raw_end:])
        decrypted = dec_aes + raw + xor_part
        fmt = _detect_format(decrypted[:16])
        if not _is_valid_image_bytes(decrypted, fmt):
            return None, None
        return decrypted, fmt

    # 旧版 XOR 格式
    key = _detect_xor_key(data)
    if key is None:
        return None, None
    decrypted = bytes(b ^ key for b in data)
    fmt = _detect_format(decrypted[:16])
    if not _is_valid_image_bytes(decrypted, fmt):
        return None, None
    return decrypted, fmt


# ─────────────────── 消息 → 图片路径 ───────────────────

def extract_md5_from_xml(xml_content):
    """从图片消息 XML 中提取 md5 属性"""
    if not xml_content:
        return None
    m = re.search(r'md5="([a-fA-F0-9]{32})"', xml_content)
    return m.group(1).lower() if m else None


def extract_image_meta(xml_content):
    """从 XML 中提取图片元信息（尺寸、大小）用于占位符显示"""
    if not xml_content:
        return None
    w = re.search(r'cdnthumbwidth="(\d+)"', xml_content)
    h = re.search(r'cdnthumbheight="(\d+)"', xml_content)
    sz = re.search(r'\blength="(\d+)"', xml_content)
    return {
        'width': int(w.group(1)) if w else 0,
        'height': int(h.group(1)) if h else 0,
        'file_size': int(sz.group(1)) if sz else 0,
    }


def find_dat_file(attach_dir, username, file_md5):
    """在 attach 目录下查找图片 .dat 文件
    路径格式: attach/<md5(username)>/<YYYY-MM>/Img/<file_md5>*.dat
    """
    if not attach_dir or not os.path.isdir(attach_dir):
        return None
    uname_hash = hashlib.md5(username.encode()).hexdigest()
    search_base = os.path.join(attach_dir, uname_hash)
    if not os.path.isdir(search_base):
        return None
    # 搜索所有月份目录
    pattern = os.path.join(search_base, "*", "Img", f"{file_md5}*.dat")
    matches = glob.glob(pattern)
    if not matches:
        return None
    # 优先非缩略图版本
    for f in sorted(matches, key=os.path.getsize, reverse=True):
        basename = os.path.basename(f)
        if not basename.endswith('_t.dat') and not basename.endswith('_t_W.dat'):
            return f
    return matches[0]  # fallback: 缩略图


class ImageCache:
    """图片解密缓存。通过 hardlink.db 做 XML-md5 → .dat 文件名映射。"""

    def __init__(self, attach_dir, contact_dir, decrypted_dir=None,
                 aes_key=None, xor_key=None, inline=False):
        """
        Args:
            inline: 为 True 时生成 base64 内联数据（增大上下文），
                    为 False 时仅保存文件路径引用（推荐）。
        """
        self.attach_dir = attach_dir
        self.img_dir = os.path.join(contact_dir, "图片")
        self.aes_key = aes_key
        self.xor_key = xor_key
        self.inline = inline
        self._cache = {}
        self._hl_map = {}
        os.makedirs(self.img_dir, exist_ok=True)
        self._load_hardlink(decrypted_dir)

    def _load_hardlink(self, decrypted_dir):
        """从 hardlink.db 加载 content_md5 → (file_name, month) 映射"""
        if not decrypted_dir:
            return
        import sqlite3
        hl_db = os.path.join(decrypted_dir, "hardlink", "hardlink.db")
        if not os.path.exists(hl_db):
            return
        try:
            conn = sqlite3.connect(hl_db)
            # 加载 dir2id 映射
            dir2id = {}
            for rowid, uname in conn.execute("SELECT rowid, username FROM dir2id").fetchall():
                dir2id[rowid] = uname
            # 加载图片映射
            for md5_hash, fname, d1, d2 in conn.execute(
                "SELECT md5, file_name, dir1, dir2 FROM image_hardlink_info_v4"
            ).fetchall():
                contact_hash = dir2id.get(d1, "")
                month = dir2id.get(d2, "")
                self._hl_map[md5_hash] = (fname, month, contact_hash)
            conn.close()
        except Exception:
            pass

    def _find_dat(self, username, content_md5):
        """通过 hardlink 映射查找 .dat 文件"""
        info = self._hl_map.get(content_md5)
        if not info:
            return None
        fname, month, contact_hash = info
        uname_hash = hashlib.md5(username.encode()).hexdigest()
        # 优先使用 hardlink 中的 contact_hash
        for ch in (contact_hash, uname_hash):
            path = os.path.join(self.attach_dir, ch, month, "Img", fname)
            if os.path.exists(path):
                return path
        # 备用：通配搜索
        return find_dat_file(self.attach_dir, username, content_md5)

    def _make_placeholder(self, xml_content, md5):
        """为无法解密的图片生成含尺寸信息的占位符"""
        meta = extract_image_meta(xml_content)
        if meta and (meta['width'] or meta['height']):
            desc = f"[图片 {meta['width']}x{meta['height']}"
            if meta['file_size']:
                desc += f", {meta['file_size']//1024}KB"
            desc += "]"
        else:
            desc = "[图片]"
        return {'placeholder': desc, 'md5': md5, 'meta': meta}

    def resolve(self, username, xml_content):
        """解析图片消息，返回 dict 或 None（含占位符信息）"""
        md5 = extract_md5_from_xml(xml_content)
        if not md5:
            return None
        if md5 in self._cache:
            return self._cache[md5]

        dat = self._find_dat(username, md5)
        if not dat:
            placeholder = self._make_placeholder(xml_content, md5)
            self._cache[md5] = placeholder
            return placeholder

        img_bytes, fmt = decrypt_dat(dat, self.aes_key, self.xor_key)
        if not img_bytes or not fmt or fmt == 'bin':
            placeholder = self._make_placeholder(xml_content, md5)
            self._cache[md5] = placeholder
            return placeholder

        out_path = os.path.join(self.img_dir, f"{md5}.{fmt}")
        with open(out_path, 'wb') as f:
            f.write(img_bytes)

        # 仅在 inline 模式下且 < 2MB 时生成 base64
        b64 = None
        if self.inline and len(img_bytes) < 2 * 1024 * 1024:
            b64 = base64.b64encode(img_bytes).decode('ascii')

        result = {
            'path': out_path, 'format': fmt, 'md5': md5,
            'base64': b64, 'size': len(img_bytes),
        }
        self._cache[md5] = result
        return result

    @property
    def stats(self):
        resolved = sum(1 for v in self._cache.values() if v and v.get('path'))
        placeholder = sum(1 for v in self._cache.values() if v and v.get('placeholder'))
        return {'resolved': resolved, 'placeholder': placeholder}
