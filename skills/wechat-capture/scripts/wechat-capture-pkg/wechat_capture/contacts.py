# -*- coding: utf-8 -*-
"""
wechat_capture.contacts — 联系人加载与搜索

从 contact.db 加载联系人表，支持基于 mtime 的缓存和模糊搜索。
从 database.py 拆分出来，降低单文件复杂度。
"""
import os
import sqlite3


# 线程安全说明：单线程导出场景下安全；并发场景需外部加锁
_contacts_cache = {}  # decrypted_dir -> (mtime, contacts_dict)


def load_contacts(decrypted_dir):
    """加载联系人表（带 mtime 缓存），返回 {username: display_name}"""
    db = os.path.join(decrypted_dir, "contact", "contact.db")
    if not os.path.exists(db):
        raise FileNotFoundError(f"Contact database not found: {db}")
    mtime = os.path.getmtime(db)
    cached = _contacts_cache.get(decrypted_dir)
    if cached and cached[0] == mtime:
        return cached[1]
    conn = sqlite3.connect(db)
    names = {}
    for username, nick, remark in conn.execute(
        "SELECT username, nick_name, remark FROM contact"
    ).fetchall():
        names[username] = remark or nick or username
    conn.close()
    _contacts_cache[decrypted_dir] = (mtime, names)
    return names


def find_contact(query, contacts):
    """模糊搜索联系人。精确匹配直接返回；子串匹配仅命中1个时返回，
    命中多个时 fail closed 抛 ValueError（隐私安全）。"""
    q = query.lower()
    # 精确匹配
    for uname, display in contacts.items():
        if q == display.lower() or q == uname.lower():
            return uname, display
    # 子串匹配
    candidates = [
        (uname, display) for uname, display in contacts.items()
        if q in display.lower() or q in uname.lower()
    ]
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        hint = "\n".join(f"  {d}  ({u})" for u, d in candidates[:10])
        raise ValueError(
            f"模糊匹配 '{query}' 命中 {len(candidates)} 个联系人，请提供更精确的名称：\n{hint}"
        )
    return None
