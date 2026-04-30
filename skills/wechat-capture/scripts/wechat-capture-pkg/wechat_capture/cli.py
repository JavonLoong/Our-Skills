# -*- coding: utf-8 -*-
"""
wechat_capture.cli — Unified command-line entry point

Usage:
  wechat-capture screenshot <contact>  [--output-dir ./output]
  wechat-capture database   <contact>  [--output-dir ./output]
  wechat-capture list       [--type private|group] [--keyword xxx]
  wechat-capture batch      [--type private|group] [--keyword xxx]
"""
import argparse
import json
import sys


def _enable_utf8_stdio():
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


def main():
    _enable_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="wechat-capture",
        description="微信聊天记录导出工具 — 截图 + 数据库 + 联系人管理",
    )
    subparsers = parser.add_subparsers(dest="mode", help="操作模式")

    # ── Screenshot mode ──
    sp_ss = subparsers.add_parser(
        "screenshot", aliases=["ss"],
        help="截图模式：自动滚动微信窗口逐页截图（零侵入）",
    )
    sp_ss.add_argument("contact", help="联系人名称（需先在微信中打开该聊天）")
    sp_ss.add_argument("--output-dir", "-o", default="./output", help="输出目录")
    sp_ss.add_argument("--max-scroll", type=int, default=150, help="向上滚动最大批次")

    # ── Database mode ──
    sp_db = subparsers.add_parser(
        "database", aliases=["db"],
        help="数据库模式：从解密后的本地数据库读取",
    )
    sp_db.add_argument("contact", help="联系人名称/备注名")
    sp_db.add_argument("--db-dir", "-d", default=None, help="解密后的数据目录路径")
    sp_db.add_argument("--output-dir", "-o", default="./微信聊天导出结果", help="输出目录")
    sp_db.add_argument("--config", "-c", default=None, help="config.json 路径")
    sp_db.add_argument("--self-wxid", default=None, help="直接指定自己的 wxid")
    sp_db.add_argument("--images", action="store_true", default=False, help="解密并嵌入图片")
    sp_db.add_argument("--voice", action="store_true", default=False, help="提取并转写语音消息")
    sp_db.add_argument("--format", "-f", default="both", choices=["html", "txt", "both"])
    sp_db.add_argument("--image-mode", default="path", choices=["path", "inline", "placeholder"],
                       help="图片嵌入模式 (默认 path)")
    sp_db.add_argument("--collaborator", default="auto", help="协作者名（默认 auto=自动隔离）")
    sp_db.add_argument("--api-key", default=None, help="AI API 密钥")
    sp_db.add_argument("--api-base-url", default=None, help="API base URL")
    sp_db.add_argument("--api-model", default=None, help="模型名")

    # ── List contacts ──
    sp_list = subparsers.add_parser(
        "list", aliases=["ls"],
        help="列出所有可导出的联系人/群聊",
    )
    sp_list.add_argument("--type", "-t", default=None, choices=["private", "group"],
                         help="筛选类型")
    sp_list.add_argument("--keyword", "-k", default=None, help="关键词过滤")
    sp_list.add_argument("--db-dir", "-d", default=None, help="解密后的数据目录路径")
    sp_list.add_argument("--json", action="store_true", default=False, help="输出 JSON 格式")

    # ── Batch export ──
    sp_batch = subparsers.add_parser(
        "batch",
        help="批量导出所有联系人/群聊",
    )
    sp_batch.add_argument("--type", "-t", default=None, choices=["private", "group"])
    sp_batch.add_argument("--keyword", "-k", default=None, help="关键词过滤")
    sp_batch.add_argument("--db-dir", "-d", default=None, help="解密后的数据目录路径")
    sp_batch.add_argument("--output-dir", "-o", default="./微信聊天导出结果")
    sp_batch.add_argument("--images", action="store_true", default=False)
    sp_batch.add_argument("--format", "-f", default="both", choices=["html", "txt", "both"])
    sp_batch.add_argument("--collaborator", default="auto", help="协作者名（默认 auto=自动隔离）")
    sp_batch.add_argument("--workers", type=int, default=1, help="并行数")

    args = parser.parse_args()

    if not args.mode:
        parser.print_help()
        sys.exit(0)

    if args.mode in ("screenshot", "ss"):
        from .screenshot import export
        result = export(
            contact_name=args.contact,
            output_dir=args.output_dir,
            max_scroll_batches=args.max_scroll,
        )
        if result.get("truncated"):
            print(f"[wechat-capture] ⚠️ {result['warning']}")

    elif args.mode in ("database", "db"):
        from .database import export
        result = export(
            contact_name=args.contact,
            decrypted_dir=args.db_dir,
            output_dir=args.output_dir,
            config_file=args.config,
            self_wxid=args.self_wxid,
            enable_images=args.images,
            enable_voice=args.voice,
            output_format=args.format,
            image_mode=args.image_mode,
            collaborator=args.collaborator,
            api_key=args.api_key,
            api_base_url=args.api_base_url,
            api_model=args.api_model,
        )
        if result:
            s = result.get("stats", {})
            fs = result.get("file_stats", {})
            print(f"[wechat-capture] 📊 消息数: {s.get('total', '?')} | "
                  f"日期: {s.get('first_date', '?')} ~ {s.get('last_date', '?')} | "
                  f"文件: {fs.get('total', 0)} (已导出 {fs.get('copied', 0)})")

    elif args.mode in ("list", "ls"):
        from .database import list_contacts
        contacts = list_contacts(
            decrypted_dir=args.db_dir,
            filter_type=args.type,
            keyword=args.keyword,
        )
        if args.json:
            print(json.dumps(contacts, ensure_ascii=False, indent=2))
        else:
            print(f"共 {len(contacts)} 个联系人/群聊：")
            for c in contacts:
                icon = "👥" if c["type"] == "group" else "👤"
                print(f"  {icon} {c['name']}  ({c['username']})")

    elif args.mode == "batch":
        from .database import batch_export
        batch_export(
            filter_type=args.type,
            keyword=args.keyword,
            max_workers=args.workers,
            decrypted_dir=args.db_dir,
            output_dir=args.output_dir,
            enable_images=args.images,
            output_format=args.format,
            collaborator=args.collaborator,
        )


if __name__ == "__main__":
    main()
