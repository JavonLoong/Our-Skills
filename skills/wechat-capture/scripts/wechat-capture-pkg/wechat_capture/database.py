# -*- coding: utf-8 -*-
"""
wechat_capture.database — 数据库模式导出编排层

职责：组织导出流程，调度各子模块完成联系人查找→消息读取→渲染→输出。
具体实现已拆分到 discovery / contacts / messages 模块。
"""
import hashlib
import os
import sqlite3

from .ai_provider import resolve_api_settings
from .contacts import load_contacts, find_contact
from .discovery import auto_resolve, get_attach_dir, ensure_image_crypto, detect_collaborator
from .fmt import sanitize_path_component, short_path
from .html_render import render_database_html
from .messages import (
    get_self_wxid, get_self_sender_id,
    find_msg_tables, find_msg_dbs,
    load_raw_rows, build_messages, build_sender_map, compute_stats,
)


# ─────────────────── 联系人列表 ───────────────────

def list_contacts(decrypted_dir=None, filter_type=None, keyword=None):
    """列出所有可导出的联系人/群聊。
    Returns: list of {name, username, type, has_messages}
    """
    decrypted_dir, _ = auto_resolve(decrypted_dir)
    contacts = load_contacts(decrypted_dir)
    msg_dbs = find_msg_dbs(decrypted_dir)

    msg_tables = set()
    for db_path in msg_dbs:
        conn = sqlite3.connect(db_path)
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'Msg_%'"
        ).fetchall():
            msg_tables.add(row[0])
        conn.close()

    results = []
    for uname, display in contacts.items():
        is_group = "@chatroom" in uname
        ctype = "group" if is_group else "private"
        if filter_type and ctype != filter_type:
            continue
        if keyword and keyword.lower() not in display.lower() and keyword.lower() not in uname.lower():
            continue
        table = "Msg_" + hashlib.md5(uname.encode()).hexdigest()
        if table in msg_tables:
            results.append({"name": display, "username": uname, "type": ctype, "has_messages": True})

    results.sort(key=lambda x: (x["type"], x["name"]))
    return results


# ─────────────────── 主导出 ───────────────────

def _build_contact_dir_name(display_name, username):
    safe_display = sanitize_path_component(display_name, fallback="contact")
    safe_username = sanitize_path_component(username, fallback="unknown")
    if safe_display.casefold() == safe_username.casefold():
        return safe_display
    return f"{safe_display}__{safe_username}"


def export(contact_name, decrypted_dir=None, output_dir="./微信聊天导出结果",
           config_file=None, self_wxid=None, enable_images=False,
           enable_voice=False, output_format="html",
           api_key=None, api_base_url=None, api_model=None,
           image_mode="path", collaborator="auto",
           _username_direct=None):
    """
    导出微信聊天记录。

    Args:
        contact_name: 联系人名或群名（支持模糊匹配），当 _username_direct 有值时此参数仅用于显示
        decrypted_dir: 解密数据目录（显式传入无效值会报错，None 则自动发现）
        output_dir: 输出根目录
        config_file: config.json 路径
        self_wxid: 自己的 wxid
        enable_images: 是否解密图片
        enable_voice: 是否提取语音
        output_format: "html" | "txt" | "both"
        image_mode: 图片嵌入模式 "path"(默认) | "inline" | "placeholder"
        collaborator: 协作者名（"auto"=自动检测, None=不隔离, 字符串=指定名称）
        _username_direct: 内部专用 — 直传 username 跳过模糊匹配（batch_export 使用）

    Returns:
        dict: 包含 html_path/txt_path, contact_name, username, messages, stats, file_stats 等
    """
    print(f"[wechat-capture] 数据库模式 — {contact_name}")

    # 0. 协作者检测（多人隔离）
    if collaborator == "auto":
        collaborator = detect_collaborator()
        if collaborator:
            print(f"[wechat-capture] 👤 自动检测协作者: {collaborator}")

    # 0b. 自动解析数据库（P1: 显式路径无效时 fail closed）
    decrypted_dir, self_wxid = auto_resolve(decrypted_dir, self_wxid)
    print(f"[wechat-capture] 数据库目录: {short_path(decrypted_dir)}")

    # 1. 联系人解析
    contacts = load_contacts(decrypted_dir)

    if _username_direct:
        # [P1 修复] batch_export 直传 username，跳过模糊匹配，避免重名问题
        username = _username_direct
        display_name = contacts.get(username, contact_name)
    else:
        result = find_contact(contact_name, contacts)
        if not result:
            candidates = [
                (u, d) for u, d in contacts.items()
                if contact_name.lower() in d.lower() or contact_name.lower() in u.lower()
            ]
            if candidates:
                print(f"[wechat-capture] ❌ 未找到精确匹配，相似联系人：")
                for u, d in candidates[:10]:
                    print(f"  {d}  ({u})")
            else:
                print("[wechat-capture] ❌ 未找到匹配的联系人")
            raise ValueError(f"Contact not found: {contact_name}")
        username, display_name = result

    print(f"[wechat-capture] ✅ 找到联系人: {display_name} ({username})")

    # 2. 查找消息表
    msg_conns, table_name = find_msg_tables(decrypted_dir, username)
    if not msg_conns:
        raise FileNotFoundError(
            f"Message table not found for {display_name}. "
            f"Expected: Msg_{hashlib.md5(username.encode()).hexdigest()}"
        )
    print(f"[wechat-capture] 消息表: {table_name} ({len(msg_conns)} shard(s))")

    # 3. sender_id 检测
    wxid = get_self_wxid(config_file=config_file, self_wxid=self_wxid)
    self_sid = get_self_sender_id(msg_conns[0], wxid) if wxid else None
    if self_sid is not None:
        print(f"[wechat-capture] ✅ 自己的 sender_id: {self_sid} (wxid: {wxid})")
    else:
        print("[wechat-capture] ⚠️ 无法确定 sender_id，使用启发式判断")

    # 4. 群聊检测 + 发送者映射
    is_group = "@chatroom" in username
    sender_map = None
    if is_group:
        sender_map = build_sender_map(msg_conns, contacts)
        print(f"[wechat-capture] 👥 群聊模式，已加载 {len(sender_map)} 个成员映射")

    # 5. 读取消息
    raw_rows = load_raw_rows(msg_conns, table_name)
    for conn in msg_conns:
        conn.close()
    print(f"[wechat-capture] 共 {len(raw_rows)} 条消息，正在处理...")

    # 6. 构建输出目录（支持协作者隔离）
    safe_name = _build_contact_dir_name(display_name, username)
    sub_type = "群聊" if is_group else "私聊"
    if collaborator:
        # 协作者导出隔离：微信聊天导出结果/<协作者>/私聊|群聊/<联系人名>/
        safe_collab = sanitize_path_component(collaborator, fallback="collaborator")
        contact_dir = os.path.join(output_dir, safe_collab, sub_type, safe_name)
    else:
        contact_dir = os.path.join(output_dir, sub_type, safe_name)
    os.makedirs(contact_dir, exist_ok=True)

    # 7. 附件根目录
    attach_dir = get_attach_dir(
        decrypted_dir=decrypted_dir,
        config_file=config_file,
    )

    # 8. 图片解析器
    img_cache = None
    if enable_images and image_mode != "placeholder":
        try:
            from .images import ImageCache
            if attach_dir:
                crypto = ensure_image_crypto(
                    decrypted_dir=decrypted_dir,
                    config_file=config_file,
                )
                img_cache = ImageCache(
                    attach_dir, contact_dir,
                    decrypted_dir=decrypted_dir,
                    aes_key=crypto["aes_key"],
                    xor_key=crypto["xor_key"],
                    inline=(image_mode == "inline"),
                )
                print(
                    f"[wechat-capture] 🖼️ 图片解析已启用 "
                    f"(AES={'有' if crypto['aes_key'] else '无，V2图片将跳过'}, "
                    f"模式={image_mode})"
                )
            else:
                print("[wechat-capture] ⚠️ 未找到附件目录，跳过图片解析")
        except ImportError:
            print("[wechat-capture] ⚠️ 图片模块导入失败，跳过图片解析")

    api_key, api_base_url, api_model = resolve_api_settings(
        api_key, api_base_url, api_model
    )

    # 9. 语音解析器
    voice_resolver = None
    if enable_voice:
        try:
            from .voice import VoiceResolver
            voice_resolver = VoiceResolver(
                decrypted_dir, contact_dir,
                api_key=api_key, api_base_url=api_base_url, api_model=api_model,
            )
            print(f"[wechat-capture] 🎤 语音解析已启用 (ASR={'AI' if api_key else '无'})")
            if not api_key:
                print("[wechat-capture]    提示：提供 api_key 可启用 AI 语音转写")
        except ImportError:
            print("[wechat-capture] ⚠️ 语音模块导入失败（需安装 pilk 或 pysilk）")

    # 10. 文件解析器（始终尝试启用）
    file_resolver = None
    try:
        from .files import FileResolver
        if attach_dir:
            file_resolver = FileResolver(attach_dir, contact_dir, username, decrypted_dir=decrypted_dir)
            print(f"[wechat-capture] 📎 文件解析已启用")
    except ImportError:
        pass

    messages = build_messages(raw_rows, self_sid, username, img_cache, sender_map,
                              is_group, voice_resolver, file_resolver)

    # 稳定4元组 API
    messages_compat = [(m[0], m[1], m[2], m[3]) for m in messages]

    # [P3 修复] file_stats 始终存在，保证返回契约稳定
    result_dict = {
        "contact_name": display_name,
        "username": username,
        "messages": messages_compat,
        "messages_full": messages,
        "stats": compute_stats(messages),
        "output_dir": contact_dir,
        "file_stats": {"total": 0, "copied": 0, "missing": 0, "errors": 0},
    }

    if output_format in ("html", "both"):
        html_path = os.path.join(contact_dir, "聊天记录.html")
        render_database_html(display_name, messages, html_path)
        result_dict["html_path"] = html_path
        sz = os.path.getsize(html_path) / 1024 / 1024
        print(f"[wechat-capture] ✅ HTML: {short_path(html_path)} ({sz:.1f} MB)")

    if output_format in ("txt", "both"):
        txt_path = os.path.join(contact_dir, "聊天记录.txt")
        _export_txt(display_name, messages, txt_path)
        result_dict["txt_path"] = txt_path
        print(f"[wechat-capture] ✅ TXT: {short_path(txt_path)}")

    if img_cache:
        result_dict["image_stats"] = img_cache.stats
        s = img_cache.stats
        print(f"[wechat-capture] 🖼️ 图片: {s['resolved']} 解密成功, {s['placeholder']} 占位符")

    if voice_resolver:
        result_dict["voice_stats"] = voice_resolver.stats
        s = voice_resolver.stats
        print(f"[wechat-capture] 🎤 语音: {s['total']} 提取, {s['decoded']} 解码, {s['transcribed']} 转写")

    if file_resolver:
        result_dict["file_stats"] = file_resolver.stats
        s = file_resolver.stats
        if s['total'] > 0:
            print(
                f"[wechat-capture] 📎 文件: {s['copied']} 已复制, "
                f"{s['missing']} 未找到, {s['errors']} 复制失败"
            )
        missing_path = file_resolver.save_missing_report(contact_dir)
        if missing_path:
            result_dict["missing_attachments"] = missing_path
            print(f"[wechat-capture] 📋 未导出文件清单: {short_path(missing_path)}")

    print(f"[wechat-capture] ✅ 完成 ({result_dict['stats']['total']} 条消息)")
    return result_dict


# ─────────────────── TXT 导出 ───────────────────

def _export_txt(contact_name, messages, output_path):
    """导出纯文本聊天记录"""
    from datetime import datetime
    lines = []
    lines.append(f"微信聊天记录 — {contact_name}")
    lines.append("=" * 50)
    last_date = None

    for msg in messages:
        ts, is_me, text, msg_type = msg[:4]
        image_info = msg[4] if len(msg) >= 5 else None
        sender_name = msg[5] if len(msg) >= 6 else None
        file_info = msg[7] if len(msg) >= 8 else None

        dt = datetime.fromtimestamp(ts)
        date_str = dt.strftime("%Y-%m-%d")
        time_str = dt.strftime("%H:%M:%S")

        if date_str != last_date:
            lines.append(f"\n--- {date_str} ---")
            last_date = date_str

        if is_me:
            sender = "我"
        elif sender_name:
            sender = sender_name
        else:
            sender = contact_name

        if msg_type == "system":
            lines.append(f"[{time_str}] [系统] {text}")
        elif file_info and file_info.get('copied'):
            rel = "./文件/" + os.path.basename(file_info['path'])
            lines.append(f"[{time_str}] {sender}: [文件: {rel}]")
        elif file_info and file_info.get('file_name'):
            lines.append(f"[{time_str}] {sender}: {text} (附件未导出)")
        elif image_info and image_info.get('path'):
            rel = "./图片/" + os.path.basename(image_info['path'])
            lines.append(f"[{time_str}] {sender}: [图片: {rel}]")
        elif image_info and image_info.get('placeholder'):
            lines.append(f"[{time_str}] {sender}: {image_info['placeholder']}")
        else:
            lines.append(f"[{time_str}] {sender}: {text}")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# ─────────────────── 批量导出 ───────────────────
# [P1 修复] 使用 username 作为稳定标识，而不是 display name

def batch_export(contact_names=None, filter_type=None, keyword=None,
                max_workers=1, **kwargs):
    """批量导出聊天记录。

    Args:
        contact_names: 联系人名列表（可以是 display name 或 username；不提供则自动发现）
        filter_type: "private" | "group" | None
        keyword: 关键词过滤
        max_workers: 并行数（>1 时并行）
        **kwargs: 传递给 export() 的参数

    P1 修复要点：自动发现模式下，全程使用 username 作为联系人标识，
    避免 display name 重名导致模糊匹配错误。
    """
    # 自动发现联系人 → 获取 (username, display_name) 对
    if not contact_names:
        contacts = list_contacts(
            decrypted_dir=kwargs.get("decrypted_dir"),
            filter_type=filter_type,
            keyword=keyword,
        )
        # 保留完整标识对
        contact_pairs = [(c["username"], c["name"]) for c in contacts]
        print(f"[wechat-capture] 自动发现 {len(contact_pairs)} 个联系人/群聊")
    else:
        # 外部传入的名字列表：视为 display name，走模糊匹配
        contact_pairs = [(None, name) for name in contact_names]

    if not contact_pairs:
        print("[wechat-capture] 未找到可导出的联系人")
        return []

    def _do_export(username, display_name):
        try:
            if username:
                # 自动发现路径：直传 username，跳过模糊匹配
                return (display_name, export(
                    display_name, _username_direct=username, **kwargs
                ))
            else:
                return (display_name, export(display_name, **kwargs))
        except Exception as e:
            print(f"[wechat-capture] ❌ {display_name}: {e}")
            return (display_name, {"error": str(e)})

    results = []
    if max_workers > 1:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(_do_export, u, d): d for u, d in contact_pairs}
            for future in as_completed(futures):
                results.append(future.result())
    else:
        for username, display_name in contact_pairs:
            print(f"\n{'='*50}")
            results.append(_do_export(username, display_name))

    ok = sum(1 for _, r in results if not isinstance(r, dict) or "error" not in r)
    print(f"\n{'='*50}")
    print(f"[wechat-capture] 批量导出完成: {ok}/{len(contact_pairs)} 成功")
    return results


# ─────────────────── 兼容旧导入 ───────────────────
# 保持旧的模块级函数可用（向后兼容）

# Re-export from sub-modules for backward compat
_auto_resolve = auto_resolve
_find_msg_dbs = find_msg_dbs
_find_msg_tables = find_msg_tables
_find_msg_table = lambda *a, **kw: (  # noqa: E731
    (lambda cs, tn: (cs[0] if cs else None, tn))(*(find_msg_tables(*a, **kw) if True else ([], None)))
)
