# -*- coding: utf-8 -*-
"""
wechat_capture.fmt — 终端输出格式化工具

解决长路径在 IDE 终端窗口中被截断的问题。将绝对路径压缩为相对路径或省略中间目录。
"""
import os
import re

# 输出前缀
TAG = "[wechat-capture]"

# 缓存工作目录，避免重复调用
_cwd = None


def _get_cwd():
    global _cwd
    if _cwd is None:
        _cwd = os.getcwd()
    return _cwd


_WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_path_component(value, fallback="untitled"):
    """Sanitize one path component for cross-platform export directories."""
    sanitized = re.sub(r'[\\/:*?"<>|]', "_", (value or "")).strip()
    sanitized = sanitized.rstrip(". ")
    sanitized = re.sub(r"\s+", " ", sanitized)
    if not sanitized:
        sanitized = fallback
    if sanitized.upper() in _WINDOWS_RESERVED_NAMES:
        sanitized = f"_{sanitized}"
    return sanitized


def short_path(path, max_len=60):
    """将长路径压缩为易读的短路径。

    策略优先级：
    1. 相对路径（相对于 cwd），如 ./scripts/wechat-decrypt/decrypted
    2. 若相对路径仍然太长，保留前缀+后缀中间用...省略
    3. 若不是 cwd 子路径，用 ~ 替换 home 目录
    """
    if not path:
        return path

    path = os.path.normpath(path)
    cwd = _get_cwd()

    # 尝试相对路径
    try:
        rel = os.path.relpath(path, cwd)
        # 如果相对路径不以 .. 开头且合理短，直接用
        if not rel.startswith(".."):
            rel = "./" + rel
            if len(rel) <= max_len:
                return rel
            # 相对路径太长，保留首尾
            return _ellipsis(rel, max_len)
    except ValueError:
        # 不同驱动器（Windows），无法计算相对路径
        pass

    # 尝试 ~ 替换 home 目录
    home = os.path.expanduser("~")
    if path.startswith(home):
        tilde = "~" + path[len(home):]
        if len(tilde) <= max_len:
            return tilde
        return _ellipsis(tilde, max_len)

    # 纯粹太长，保留首尾
    if len(path) > max_len:
        return _ellipsis(path, max_len)
    return path


def _ellipsis(path, max_len):
    """保留路径首尾，中间用 ... 省略"""
    if len(path) <= max_len:
        return path
    # 保留最后一个目录+文件名（通常最有意义）
    sep = os.sep
    parts = path.split(sep)
    # 至少保留前2段和后2段
    if len(parts) <= 4:
        return path
    head = sep.join(parts[:2])
    tail = sep.join(parts[-2:])
    result = head + sep + "..." + sep + tail
    if len(result) > max_len and len(parts) > 5:
        head = parts[0]
        tail = sep.join(parts[-2:])
        result = head + sep + "..." + sep + tail
    return result
