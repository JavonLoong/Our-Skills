# -*- coding: utf-8 -*-
"""
wechat_capture.messages — 消息读取、解析与构建

职责：消息表查找、行加载、内容格式化、消息列表构建。
从 database.py 拆分出来，降低单文件复杂度。
"""
import hashlib
import os
import re
import sqlite3


# ─────────────────── Self ID 检测 ───────────────────

def get_self_wxid(config_file=None, self_wxid=None):
    """按优先级确定 self wxid: 直传参数 > config.json"""
    if self_wxid:
        return self_wxid
    if config_file and os.path.exists(config_file):
        try:
            import json
            with open(config_file, encoding="utf-8") as f:
                cfg = json.load(f)
            db_dir = cfg.get("db_dir", "")
            m = re.search(r"(wxid_[a-z0-9]+)", db_dir)
            if m:
                return m.group(1)
        except Exception:
            pass
    return None


def get_self_sender_id(conn, self_wxid):
    """从 Name2Id 表查找 self wxid 对应的 sender_id"""
    if not self_wxid:
        return None
    try:
        rows = conn.execute("SELECT rowid, user_name FROM Name2Id").fetchall()
        for rowid, uname in rows:
            if uname == self_wxid:
                return rowid
    except Exception:
        pass
    return None


# ─────────────────── 消息表查找 ───────────────────

def find_msg_dbs(decrypted_dir):
    """查找所有 message_N.db 文件"""
    msg_dir = os.path.join(decrypted_dir, "message")
    if not os.path.isdir(msg_dir):
        return []
    return sorted(
        os.path.join(msg_dir, f)
        for f in os.listdir(msg_dir)
        if re.match(r"message_\d+\.db$", f)
    )


def find_msg_tables(decrypted_dir, username):
    """查找指定用户的消息表（跨所有 shard），返回 ([conn, ...], table_name)"""
    table_name = "Msg_" + hashlib.md5(username.encode()).hexdigest()
    conns = []
    for db_path in find_msg_dbs(decrypted_dir):
        conn = sqlite3.connect(db_path)
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        if exists:
            conns.append(conn)
            continue
        conn.close()
    return conns, table_name if conns else None


# ─────────────────── 消息解析 ───────────────────

def _decompress_content(content, ct):
    """解压消息内容（支持 zstd）"""
    if ct == 4 and isinstance(content, bytes):
        try:
            import zstandard
            return zstandard.ZstdDecompressor().decompress(content).decode("utf-8", errors="replace")
        except Exception:
            pass
    if isinstance(content, bytes):
        return content.decode("utf-8", errors="replace")
    return content or ""


def _parse_type(local_type):
    t = int(local_type) if local_type else 0
    if t > 0xFFFFFFFF:
        return t & 0xFFFFFFFF, t >> 32
    return t, 0


def _strip_group_prefix(content):
    """去除群聊消息的 wxid_xxx:\\n 前缀，返回 (实际内容, 推断的发送者wxid)"""
    if content and isinstance(content, str) and ":\n" in content:
        prefix, _, body = content.partition(":\n")
        if (prefix.startswith("wxid_")
                or "@" in prefix
                or (len(prefix) < 40 and re.match(r'^[a-zA-Z0-9_-]+$', prefix))):
            return body, prefix
    return content, None


def build_sender_map(conn_or_conns, contacts):
    """构建 sender_id → 显示名映射（群聊用）"""
    sender_map = {}
    conns = conn_or_conns if isinstance(conn_or_conns, (list, tuple)) else [conn_or_conns]
    for conn in conns:
        try:
            for rowid, uname in conn.execute("SELECT rowid, user_name FROM Name2Id").fetchall():
                sender_map[rowid] = contacts.get(uname, uname)
        except Exception:
            pass
    return sender_map


def load_raw_rows(conns, table_name):
    """从所有 shard 加载原始行并排序去重"""
    raw_rows = []
    seen = set()
    for conn in conns:
        rows = conn.execute(f"""
            SELECT local_id, local_type, create_time, real_sender_id, message_content,
                   WCDB_CT_message_content
            FROM [{table_name}]
            ORDER BY create_time ASC
        """).fetchall()
        for row in rows:
            if row in seen:
                continue
            seen.add(row)
            raw_rows.append(row)
    raw_rows.sort(key=lambda row: (row[2], row[0]))
    return raw_rows


def format_content(local_type, content):
    """消息类型 → 显示文本 + 类型标签 + appmsg 元信息"""
    base, _ = _parse_type(local_type)
    type_map = {
        1: (content, "text"),
        3: ("[图片]", "meta"),
        34: ("[语音消息]", "meta"),
        43: ("[视频]", "meta"),
        47: ("[表情包]", "meta"),
        48: ("[位置]", "meta"),
        50: ("[语音通话]", "meta"),
        10000: (content or "[系统消息]", "system"),
        10002: ("[撤回了一条消息]", "system"),
    }
    if base in type_map:
        return type_map[base][0], type_map[base][1], None
    if base == 49:
        from .files import parse_appmsg, format_appmsg_text
        meta = parse_appmsg(content)
        text, msg_type = format_appmsg_text(meta)
        return text, msg_type, meta
    return content or f"[type={local_type}]", "meta", None


def build_messages(raw_rows, self_sid, username, img_cache=None,
                   sender_map=None, is_group=False, voice_resolver=None,
                   file_resolver=None):
    """构建消息列表。
    消息元组: (timestamp, is_me, text, msg_type, image_info, sender_name, voice_info, file_info)
    """
    messages = []
    for local_id, local_type, create_time, real_sender_id, content, ct in raw_rows:
        content = _decompress_content(content, ct)
        text, msg_type, appmsg_meta = format_content(local_type, content)
        is_me = (real_sender_id == self_sid) if self_sid is not None else (real_sender_id == 0)
        sender_name = None
        if is_group:
            if msg_type == "text":
                text, _prefix_id = _strip_group_prefix(text)
            sender_name = sender_map.get(real_sender_id) if sender_map else None
        # 图片
        image_info = None
        base, _ = _parse_type(local_type)
        if base == 3 and img_cache is not None:
            image_info = img_cache.resolve(username, content)
        # 语音
        voice_info = None
        if base == 34 and voice_resolver is not None:
            voice_info = voice_resolver.resolve(local_id)
            if voice_info:
                dur = voice_info.get('duration_s', '?')
                asr_text = voice_info.get('text')
                if asr_text:
                    text = f"[语音 {dur}s] {asr_text}"
                    msg_type = "text"
                else:
                    text = f"[语音消息 {dur}s]"
        # 文件
        file_info = None
        if base == 49 and file_resolver is not None and appmsg_meta is not None:
            file_info = file_resolver.resolve(appmsg_meta)
            if file_info and file_info.get('copied'):
                fname = file_info.get('file_name', '')
                text = f"[文件] {fname} (已导出)"
        messages.append((create_time, is_me, text, msg_type, image_info, sender_name, voice_info, file_info))
    return messages


def compute_stats(messages):
    """计算消息统计信息"""
    from datetime import datetime
    me_count = sum(1 for m in messages if m[1] and m[3] != "system")
    them_count = sum(1 for m in messages if not m[1] and m[3] != "system")
    first_date = datetime.fromtimestamp(messages[0][0]).strftime("%Y-%m-%d") if messages else "—"
    last_date = datetime.fromtimestamp(messages[-1][0]).strftime("%Y-%m-%d") if messages else "—"
    return {
        "me_count": me_count, "them_count": them_count,
        "first_date": first_date, "last_date": last_date, "total": len(messages),
    }
