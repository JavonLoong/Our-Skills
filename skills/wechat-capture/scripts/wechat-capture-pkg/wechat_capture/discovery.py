# -*- coding: utf-8 -*-
"""
wechat_capture.discovery — 自动发现、解密与路径解析

职责：定位解密数据库目录、增量解密检测、工具链集成。
从 database.py 拆分出来，降低单文件复杂度。
"""
import glob
import json
import os
import platform
import re
import sqlite3
import subprocess
import sys

from .fmt import short_path


# ─────────────────── 校验 ───────────────────

def _is_valid_decrypted_dir(path):
    """检查目录是否为有效的解密数据库目录"""
    if not path or not os.path.isdir(path):
        return False
    contact_db = os.path.join(path, "contact", "contact.db")
    if not os.path.exists(contact_db):
        return False
    try:
        conn = sqlite3.connect(contact_db)
        conn.execute("SELECT 1 FROM contact LIMIT 1").fetchone()
        conn.close()
        return True
    except Exception:
        return False


# ─────────────────── 路径发现 ───────────────────

def _find_xwechat_db_storage():
    """自动查找 xwechat_files 下的 db_storage 目录（Windows）"""
    if platform.system().lower() != "windows":
        return None
    appdata = os.environ.get("APPDATA", "")
    config_dir = os.path.join(appdata, "Tencent", "xwechat", "config")
    if not os.path.isdir(config_dir):
        return None
    data_roots = []
    for ini_file in glob.glob(os.path.join(config_dir, "*.ini")):
        try:
            for enc in ("utf-8", "gbk"):
                try:
                    with open(ini_file, "r", encoding=enc) as f:
                        content = f.read(1024).strip()
                    break
                except UnicodeDecodeError:
                    continue
            else:
                continue
            if content and not any(c in content for c in "\n\r\x00") and os.path.isdir(content):
                data_roots.append(content)
        except OSError:
            continue
    candidates = []
    for root in data_roots:
        for match in glob.glob(os.path.join(root, "xwechat_files", "*", "db_storage")):
            if os.path.isdir(match):
                candidates.append(match)
    # 按 message 目录修改时间排序，优先最近活跃
    candidates.sort(key=lambda p: os.path.getmtime(
        os.path.join(p, "message") if os.path.isdir(os.path.join(p, "message")) else p
    ), reverse=True)
    return candidates[0] if candidates else None


def _infer_wxid_from_path(path):
    """从路径中提取 wxid"""
    if not path:
        return None
    m = re.search(r"(wxid_[a-z0-9]+)", path)
    return m.group(1) if m else None


def _find_wechat_decrypt_tool():
    """定位 skill 内置的 wechat-decrypt 工具目录（完全自包含，不依赖外部目录）。"""
    # wechat_capture/ 包所在目录
    pkg_dir = os.path.dirname(os.path.abspath(__file__))
    # skill 内置路径: pkg_dir/../wechat-decrypt/main.py
    #    即 scripts/wechat-capture-pkg/wechat_capture/ → scripts/wechat-decrypt/
    scripts_dir = os.path.dirname(os.path.dirname(pkg_dir))
    bundled = os.path.join(scripts_dir, "wechat-decrypt", "main.py")
    if os.path.exists(bundled):
        return os.path.dirname(bundled)
    return None


# ─────────────────── 增量解密 ───────────────────

def _needs_redecrypt(tool_dir):
    """增量解密：检查加密数据库是否有更新"""
    decrypted = os.path.join(tool_dir, "decrypted")
    config_path = os.path.join(tool_dir, "config.json")
    if not os.path.exists(config_path) or not _is_valid_decrypted_dir(decrypted):
        return True
    try:
        with open(config_path, encoding="utf-8") as f:
            db_dir = json.load(f).get("db_dir", "")
        if not db_dir or not os.path.isdir(db_dir):
            return True
        enc_msg = os.path.join(db_dir, "message")
        dec_msg = os.path.join(decrypted, "message")
        if not os.path.isdir(enc_msg) or not os.path.isdir(dec_msg):
            return True
        enc_mtime = max(
            (os.path.getmtime(os.path.join(enc_msg, f))
             for f in os.listdir(enc_msg) if f.endswith(".db")),
            default=0,
        )
        dec_mtime = max(
            (os.path.getmtime(os.path.join(dec_msg, f))
             for f in os.listdir(dec_msg) if f.endswith(".db")),
            default=0,
        )
        return enc_mtime > dec_mtime
    except Exception:
        return True


def _auto_decrypt(tool_dir):
    """调用 wechat-decrypt 执行解密（支持增量检测），返回解密目录路径"""
    decrypted = os.path.join(tool_dir, "decrypted")
    keys_file = os.path.join(tool_dir, "all_keys.json")
    if os.path.exists(keys_file) and _is_valid_decrypted_dir(decrypted):
        if not _needs_redecrypt(tool_dir):
            print("[wechat-capture] ✅ 解密数据库是最新的，跳过解密")
            return decrypted
        print("[wechat-capture] 🔄 检测到新消息，增量解密中...")
    else:
        print("[wechat-capture] 🔄 正在提取密钥并解密数据库...")
    result = subprocess.run(
        [sys.executable, "main.py", "decrypt"],
        cwd=tool_dir, capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        if _is_valid_decrypted_dir(decrypted):
            print("[wechat-capture] ⚠️ 增量解密失败，使用已有数据")
            return decrypted
        print(f"[wechat-capture] ❌ 解密失败:\n{result.stdout[:200]}\n{result.stderr[:200]}")
        raise RuntimeError("wechat-decrypt 解密失败，请确认微信正在运行且具有管理员权限")
    if _is_valid_decrypted_dir(decrypted):
        print("[wechat-capture] ✅ 解密完成")
        return decrypted
    raise RuntimeError(f"解密目录无效: {decrypted}")


# ─────────────────── 核心：自动解析 ───────────────────
# [P1 修复] 显式传入的路径必须校验通过否则报错，仅 None 才触发自动发现

def auto_resolve(decrypted_dir=None, self_wxid=None):
    """
    全自动解析：定位解密数据库 + 推断 self_wxid。

    **P1 安全约束**: 如果调用方显式传入了 decrypted_dir（非 None），
    则必须校验通过，否则直接报错——不会静默回退到自动发现。
    仅当 decrypted_dir 为 None 时才触发自动发现链路。

    返回 (decrypted_dir, self_wxid)。
    """
    # ── 1. 显式传入路径 → fail closed ──
    if decrypted_dir is not None:
        if not _is_valid_decrypted_dir(decrypted_dir):
            raise ValueError(
                f"显式指定的解密目录无效或不可读: {decrypted_dir}\n"
                f"请检查: (1) 目录是否存在 (2) contact/contact.db 是否可读 "
                f"(3) 是否已完成解密。\n"
                f"如需自动发现，请不要传入 decrypted_dir 参数。"
            )
        wxid = self_wxid or _infer_wxid_from_path(decrypted_dir)
        return decrypted_dir, wxid

    # ── 2. 自动发现：查找 wechat-decrypt 工具下的已解密数据 ──
    tool_dir = _find_wechat_decrypt_tool()
    if tool_dir:
        cached = os.path.join(tool_dir, "decrypted")
        if _is_valid_decrypted_dir(cached):
            if _needs_redecrypt(tool_dir):
                print("[wechat-capture] 🔄 检测到新消息，触发增量解密...")
                try:
                    cached = _auto_decrypt(tool_dir)
                except Exception as e:
                    print(f"[wechat-capture] ⚠️ 增量解密失败，使用已有数据: {e}")
            else:
                print(f"[wechat-capture] 📂 自动发现解密数据库（已是最新）: {short_path(cached)}")
            config_path = os.path.join(tool_dir, "config.json")
            wxid = self_wxid
            if not wxid and os.path.exists(config_path):
                try:
                    with open(config_path, encoding="utf-8") as f:
                        wxid = _infer_wxid_from_path(json.load(f).get("db_dir", ""))
                except Exception:
                    pass
            return cached, wxid or _infer_wxid_from_path(cached)

    # ── 3. 查找加密数据库 → 自动解密 ──
    encrypted_dir = _find_xwechat_db_storage()
    if encrypted_dir and tool_dir:
        print(f"[wechat-capture] 🔍 发现加密数据库: {short_path(encrypted_dir)}")
        decrypted = _auto_decrypt(tool_dir)
        wxid = self_wxid or _infer_wxid_from_path(encrypted_dir)
        return decrypted, wxid

    # ── 4. 全部失败 ──
    msg = "无法自动定位微信数据库。"
    if not tool_dir:
        msg += " 未找到 wechat-decrypt 工具（应在 skill 内置的 scripts/wechat-decrypt/ 下）。"
    if not encrypted_dir:
        msg += " 未找到微信 xwechat_files 数据目录。"
    msg += " 请手动提供 decrypted_dir 参数。"
    raise FileNotFoundError(msg)


def get_attach_dir(decrypted_dir=None, config_file=None):
    """获取微信附件根目录（图片/语音/文件共用）"""
    tool_dir = _find_wechat_decrypt_tool()
    if not tool_dir:
        return None
    config_path = os.path.join(tool_dir, "config.json")
    if not os.path.exists(config_path):
        return None
    try:
        with open(config_path, encoding="utf-8") as f:
            db_dir = json.load(f).get("db_dir", "")
        base = os.path.dirname(db_dir)
        attach = os.path.join(base, "msg", "attach")
        return attach if os.path.isdir(attach) else None
    except Exception:
        return None


def ensure_image_crypto():
    """确保图片解密所需密钥可用，返回 {'aes_key', 'xor_key'}"""
    tool_dir = _find_wechat_decrypt_tool()
    if not tool_dir:
        return {"aes_key": None, "xor_key": 0x88}
    cfg_path = os.path.join(tool_dir, "config.json")

    def _read():
        if not os.path.exists(cfg_path):
            return {"aes_key": None, "xor_key": 0x88}
        try:
            with open(cfg_path, encoding="utf-8") as f:
                cfg = json.load(f)
            return {
                "aes_key": cfg.get("image_aes_key"),
                "xor_key": cfg.get("image_xor_key", 0x88),
            }
        except Exception:
            return {"aes_key": None, "xor_key": 0x88}

    keys = _read()
    if keys["aes_key"]:
        return keys
    key_script = os.path.join(tool_dir, "find_image_key.py")
    if not os.path.exists(key_script):
        return keys
    print("[wechat-capture] 🔑 正在自动提取图片 AES 密钥...")
    try:
        subprocess.run(
            [sys.executable, key_script],
            cwd=tool_dir, capture_output=True, text=True, timeout=30,
        )
        keys = _read()
        if keys["aes_key"]:
            print("[wechat-capture] ✅ 图片解密密钥提取成功")
            return keys
    except (subprocess.TimeoutExpired, Exception):
        pass
    print("[wechat-capture] ⚠️ AES 密钥提取失败，V2 图片将显示占位符")
    return keys


# ─────────────────── 多人协作：协作者检测 ───────────────────

def _default_image_crypto_v2():
    return {"aes_key": None, "xor_key": 0x88}


def _read_json_file_v2(path):
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _bundled_config_path_v2():
    tool_dir = _find_wechat_decrypt_tool()
    if not tool_dir:
        return None
    cfg_path = os.path.join(tool_dir, "config.json")
    return cfg_path if os.path.exists(cfg_path) else None


def _db_dir_to_attach_dir_v2(db_dir):
    if not db_dir:
        return None
    base_dir = os.path.dirname(db_dir) if os.path.basename(db_dir) == "db_storage" else db_dir
    attach_dir = os.path.join(base_dir, "msg", "attach")
    return attach_dir if os.path.isdir(attach_dir) else None


def _looks_like_same_account_v2(decrypted_dir, db_dir):
    if not decrypted_dir or not db_dir:
        return True
    decrypted_wxid = _infer_wxid_from_path(decrypted_dir)
    db_wxid = _infer_wxid_from_path(db_dir)
    if decrypted_wxid and db_wxid:
        return decrypted_wxid == db_wxid
    return True


def get_attach_dir(decrypted_dir=None, config_file=None):
    """Resolve the attachment directory using explicit inputs before bundled config."""
    seen = set()

    if config_file:
        cfg = _read_json_file_v2(config_file)
        attach_dir = _db_dir_to_attach_dir_v2((cfg or {}).get("db_dir"))
        if attach_dir:
            seen.add(os.path.normcase(os.path.normpath(attach_dir)))
            return attach_dir

    if decrypted_dir:
        for candidate in (
            os.path.join(os.path.dirname(decrypted_dir), "msg", "attach"),
            os.path.join(os.path.dirname(os.path.dirname(decrypted_dir)), "msg", "attach"),
        ):
            normalized = os.path.normcase(os.path.normpath(candidate))
            if os.path.isdir(candidate) and normalized not in seen:
                return candidate

    bundled_cfg_path = _bundled_config_path_v2()
    bundled_cfg = _read_json_file_v2(bundled_cfg_path)
    bundled_db_dir = (bundled_cfg or {}).get("db_dir")
    if bundled_cfg_path and _looks_like_same_account_v2(decrypted_dir, bundled_db_dir):
        return _db_dir_to_attach_dir_v2(bundled_db_dir)
    return None


def ensure_image_crypto(decrypted_dir=None, config_file=None):
    """Read image crypto from the matching config and avoid cross-account fallback."""
    bundled_cfg_path = _bundled_config_path_v2()
    cfg_path = config_file if config_file and os.path.exists(config_file) else None

    if cfg_path:
        cfg = _read_json_file_v2(cfg_path) or {}
        keys = {
            "aes_key": cfg.get("image_aes_key"),
            "xor_key": cfg.get("image_xor_key", 0x88),
        }
        if keys["aes_key"] or cfg_path != bundled_cfg_path:
            return keys
    elif bundled_cfg_path:
        bundled_cfg = _read_json_file_v2(bundled_cfg_path) or {}
        bundled_db_dir = bundled_cfg.get("db_dir")
        if not _looks_like_same_account_v2(decrypted_dir, bundled_db_dir):
            return _default_image_crypto_v2()
        keys = {
            "aes_key": bundled_cfg.get("image_aes_key"),
            "xor_key": bundled_cfg.get("image_xor_key", 0x88),
        }
        if keys["aes_key"]:
            return keys
    else:
        return _default_image_crypto_v2()

    tool_dir = _find_wechat_decrypt_tool()
    key_script = os.path.join(tool_dir, "find_image_key.py") if tool_dir else None
    if not key_script or not bundled_cfg_path or not os.path.exists(key_script):
        return _default_image_crypto_v2()

    print("[wechat-capture] 🔑 正在自动提取图片 AES 密钥...")
    try:
        subprocess.run(
            [sys.executable, key_script],
            cwd=tool_dir,
            capture_output=True,
            text=True,
            timeout=30,
        )
        cfg = _read_json_file_v2(bundled_cfg_path) or {}
        keys = {
            "aes_key": cfg.get("image_aes_key"),
            "xor_key": cfg.get("image_xor_key", 0x88),
        }
        if keys["aes_key"]:
            print("[wechat-capture] ✅ 图片解密密钥提取成功")
            return keys
    except (subprocess.TimeoutExpired, Exception):
        pass

    print("[wechat-capture] ⚠️ AES 密钥提取失败，V2 图片将显示占位符")
    return _default_image_crypto_v2()


def find_workspace_root():
    """向上查找包含 PROPOSAL_STATE.json 的工作区根目录"""
    skill_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    search = skill_dir
    for _ in range(10):
        if os.path.exists(os.path.join(search, "PROPOSAL_STATE.json")):
            return search
        parent = os.path.dirname(search)
        if parent == search:
            break
        search = parent
    return None


def detect_collaborator():
    """自动检测当前协作者名称，用于导出目录隔离。

    检测策略（按优先级）：
    1. 环境变量 WECHAT_CAPTURE_COLLABORATOR（显式覆盖）
    2. 从 PROPOSAL_STATE.json 的 collaborators 注册表匹配：
       a. 按 IDE 类型匹配（检测当前进程环境判断 IDE）
       b. 按 git user.name 匹配
    3. 回退到 git user.name 原始值
    4. 回退到 OS 用户名

    返回协作者名称或 None（无法检测时）。
    """
    # 1. 环境变量显式覆盖
    env_collab = os.environ.get("WECHAT_CAPTURE_COLLABORATOR")
    if env_collab:
        return env_collab

    # 2. 从 PROPOSAL_STATE.json 查协作者注册表
    ws_root = find_workspace_root()
    collaborators = {}
    if ws_root:
        try:
            state_path = os.path.join(ws_root, "PROPOSAL_STATE.json")
            with open(state_path, encoding="utf-8") as f:
                state = json.load(f)
            collaborators = state.get("collaborators", {})
        except Exception:
            pass

    if collaborators:
        # 2a. 按 git user.name 匹配
        git_name = _get_git_user_name(ws_root)
        if git_name:
            # 精确匹配协作者名
            if git_name in collaborators:
                return git_name
            # 匹配 gitName（注册表中的 git user.name 映射）
            for name, info in collaborators.items():
                if isinstance(info, dict) and info.get("gitName") == git_name:
                    return name
            # 匹配 displayName
            for name, info in collaborators.items():
                if isinstance(info, dict) and info.get("displayName") == git_name:
                    return name
            # 子串匹配
            for name in collaborators:
                if name in git_name or git_name in name:
                    return name

    # 3. 回退到 git user.name 原始值
    git_name = _get_git_user_name(ws_root or ".")
    if git_name:
        return git_name

    # 4. 回退到 OS 用户名
    return os.environ.get("USERNAME") or os.environ.get("USER")


def _get_git_user_name(cwd=None):
    """获取 git user.name"""
    try:
        result = subprocess.run(
            ["git", "config", "user.name"],
            capture_output=True, text=True, timeout=5,
            cwd=cwd,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass
    return None
