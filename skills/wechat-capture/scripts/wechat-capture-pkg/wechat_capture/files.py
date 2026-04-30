# -*- coding: utf-8 -*-
"""
wechat_capture.files - appmsg file parsing and local attachment export.

This module handles:
1. parsing type=49 appmsg XML into structured metadata
2. locating local file attachments under WeChat's msg/file tree
3. copying resolved files into the export directory
"""
import glob
import hashlib
import json
import os
import re
import shutil
import sqlite3


APPMSG_FILE = 6
APPMSG_MUSIC = 3
APPMSG_VIDEO = 4
APPMSG_LINK = 5
APPMSG_EMOJI = 8
APPMSG_FORWARD = 19
APPMSG_MINIAPP = 33
APPMSG_MINIAPP2 = 36
APPMSG_QUOTE = 57
APPMSG_TRANSFER = 2000
APPMSG_RED_PACKET = 2001

_SUBTYPE_LABELS = {
    APPMSG_FILE: "文件",
    APPMSG_MUSIC: "音乐",
    APPMSG_VIDEO: "视频号",
    APPMSG_LINK: "链接",
    APPMSG_EMOJI: "表情",
    APPMSG_FORWARD: "合并转发",
    APPMSG_MINIAPP: "小程序",
    APPMSG_MINIAPP2: "小程序",
    APPMSG_QUOTE: "引用",
    APPMSG_TRANSFER: "转账",
    APPMSG_RED_PACKET: "红包",
}

_MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
_HASH_RE = re.compile(r"^[0-9a-f]{32}$")


def parse_appmsg(xml_content):
    """Parse type=49 XML content into a structured metadata dict."""
    if not xml_content or not isinstance(xml_content, str):
        return None

    result = {}

    m = re.search(r"<type>(\d+)</type>", xml_content)
    subtype = int(m.group(1)) if m else 0
    result["subtype"] = subtype
    result["label"] = _SUBTYPE_LABELS.get(subtype, "链接")

    m = re.search(r"<title>(.*?)</title>", xml_content, re.S)
    result["title"] = _strip_cdata(m.group(1).strip()) if m else ""

    m = re.search(r"<des>(.*?)</des>", xml_content, re.S)
    result["des"] = _strip_cdata(m.group(1).strip()) if m else ""

    m = re.search(r"<url>(.*?)</url>", xml_content, re.S)
    result["url"] = m.group(1).strip() if m else ""

    if subtype == APPMSG_FILE:
        m = re.search(r"<attachfilename>(.*?)</attachfilename>", xml_content, re.S)
        if not m:
            m = re.search(r"<title>(.*?)</title>", xml_content, re.S)
        file_name = _strip_cdata(m.group(1).strip()) if m else ""
        result["file_name"] = file_name
        result["file_ext"] = os.path.splitext(file_name)[1].lower() if file_name else ""

        m = re.search(r"<totallen>(\d+)</totallen>", xml_content)
        result["file_size"] = int(m.group(1)) if m else 0

        m = re.search(r"<md5>(.*?)</md5>", xml_content)
        result["file_md5"] = m.group(1).strip().lower() if m else ""

        m = re.search(r"<cdnattachurl>(.*?)</cdnattachurl>", xml_content, re.S)
        result["cdn_url"] = m.group(1).strip() if m else ""

        m = re.search(r"<aeskey>(.*?)</aeskey>", xml_content)
        result["aes_key"] = m.group(1).strip() if m else ""

    return result


def format_appmsg_text(meta):
    """Build a readable text placeholder plus exported message type."""
    if not meta:
        return "[链接/文件]", "meta"

    subtype = meta.get("subtype", 0)
    title = meta.get("title", "")
    label = meta.get("label", "链接")

    if subtype == APPMSG_FILE:
        file_name = meta.get("file_name", "")
        file_size = meta.get("file_size", 0)
        if file_name:
            size_str = _human_size(file_size) if file_size else ""
            suffix = f" ({size_str})" if size_str else ""
            return f"[文件] {file_name}{suffix}", "file"
        return "[文件]", "file"

    if subtype == APPMSG_TRANSFER:
        return f"[转账] {title}" if title else "[转账]", "meta"

    if subtype == APPMSG_RED_PACKET:
        return f"[红包] {title}" if title else "[红包]", "meta"

    if subtype == APPMSG_QUOTE:
        return title or "[引用消息]", "text"

    if subtype == APPMSG_FORWARD:
        return f"[合并转发] {title}" if title else "[合并转发]", "meta"

    if subtype in (APPMSG_MINIAPP, APPMSG_MINIAPP2):
        return f"[小程序] {title[:60]}" if title else "[小程序]", "meta"

    if title:
        return f"[{label}] {title[:80]}", "meta"
    return f"[{label}]", "meta"


def _strip_cdata(text):
    if text.startswith("<![CDATA["):
        text = text[9:]
        if text.endswith("]]>"):
            text = text[:-3]
    return text


def _human_size(size_bytes):
    """Format bytes into a readable string."""
    if size_bytes < 1024:
        return f"{size_bytes}B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f}KB"
    if size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / 1024 / 1024:.1f}MB"
    return f"{size_bytes / 1024 / 1024 / 1024:.1f}GB"


class FileResolver:
    """Locate local WeChat file attachments and copy them into the export tree."""

    def __init__(self, attach_dir, contact_dir, username, decrypted_dir=None):
        self.attach_dir = attach_dir
        self.username = username
        self.contact_hash = hashlib.md5(username.encode("utf-8")).hexdigest()
        self.file_dir = os.path.join(contact_dir, "文件")
        self.msg_dir = os.path.dirname(attach_dir) if attach_dir else None
        self.file_root = os.path.join(self.msg_dir, "file") if self.msg_dir else None
        self._cache = {}
        self._missing = []
        self._errors = []
        self._hl_map = {}
        os.makedirs(self.file_dir, exist_ok=True)
        self._load_hardlink(decrypted_dir)

    def _load_hardlink(self, decrypted_dir):
        if not decrypted_dir:
            return
        hl_db = os.path.join(decrypted_dir, "hardlink", "hardlink.db")
        if not os.path.exists(hl_db):
            return
        try:
            conn = sqlite3.connect(hl_db)
            dir2id = {
                rowid: value
                for rowid, value in conn.execute("SELECT rowid, username FROM dir2id").fetchall()
            }
            rows = conn.execute(
                "SELECT md5, file_name, dir1, dir2 FROM file_hardlink_info_v4"
            ).fetchall()
            conn.close()
        except Exception:
            return

        for file_md5, file_name, dir1, dir2 in rows:
            values = [dir2id.get(dir1, ""), dir2id.get(dir2, "")]
            month = ""
            contact_hash = ""
            for value in values:
                if not value:
                    continue
                value = value.lower()
                if not month and _MONTH_RE.match(value):
                    month = value
                    continue
                if not contact_hash and _HASH_RE.match(value):
                    contact_hash = value
            self._hl_map.setdefault(file_md5, []).append(
                {
                    "file_name": file_name or "",
                    "month": month,
                    "contact_hash": contact_hash,
                }
            )

    def _candidate_names(self, file_name, file_md5=None, alt_name=None):
        seen = set()
        names = []

        for value in (file_name, alt_name):
            if not value:
                continue
            for candidate in (value, re.sub(r'[\\/:*?"<>|]', "_", value)):
                key = candidate.lower()
                if candidate and key not in seen:
                    seen.add(key)
                    names.append(candidate)

        if file_md5:
            key = file_md5.lower()
            if key not in seen:
                seen.add(key)
                names.append(file_md5)

        return names

    def _month_dirs(self):
        if not self.file_root or not os.path.isdir(self.file_root):
            return []
        months = [
            entry.name
            for entry in os.scandir(self.file_root)
            if entry.is_dir() and _MONTH_RE.match(entry.name)
        ]
        months.sort(reverse=True)
        return months

    def _search_in_month(self, month_dir, file_name, file_md5, alt_name=None):
        if not os.path.isdir(month_dir):
            return None

        candidates = self._candidate_names(file_name, file_md5=file_md5, alt_name=alt_name)
        matches = []

        for candidate in candidates:
            escaped = glob.escape(candidate)
            for pattern in (
                os.path.join(month_dir, escaped),
                os.path.join(month_dir, f"*{escaped}"),
                os.path.join(month_dir, f"{escaped}*"),
                os.path.join(month_dir, f"*{escaped}*"),
            ):
                matches.extend(glob.glob(pattern))

        if not matches and file_md5:
            matches.extend(glob.glob(os.path.join(month_dir, f"{file_md5}*")))

        if not matches:
            return None

        unique = []
        seen = set()
        for path in matches:
            if not os.path.isfile(path):
                continue
            key = os.path.normcase(os.path.normpath(path))
            if key in seen:
                continue
            seen.add(key)
            unique.append(path)

        if not unique:
            return None

        def rank(path):
            base = os.path.basename(path).lower()
            score = 0
            exact_names = [n.lower() for n in self._candidate_names(file_name, alt_name=alt_name)]
            if base in exact_names:
                score += 100
            if any(base.endswith(name) for name in exact_names):
                score += 40
            if file_md5 and file_md5.lower() in base:
                score += 20
            return (score, os.path.getmtime(path), os.path.getsize(path))

        unique.sort(key=rank, reverse=True)
        return unique[0]

    def _find_file(self, file_md5, file_name):
        if not self.file_root or not os.path.isdir(self.file_root):
            return None

        for info in self._hl_map.get(file_md5, []):
            month = info.get("month")
            alt_name = info.get("file_name")
            if not month:
                continue
            month_dir = os.path.join(self.file_root, month)
            path = self._search_in_month(month_dir, file_name, file_md5, alt_name=alt_name)
            if path:
                return path

        months = self._month_dirs()
        for month in months:
            month_dir = os.path.join(self.file_root, month)
            path = self._search_in_month(month_dir, file_name, file_md5)
            if path:
                return path

        if file_md5:
            pattern = os.path.join(self.file_root, "*", f"{file_md5}*")
            matches = [path for path in glob.glob(pattern) if os.path.isfile(path)]
            if matches:
                matches.sort(key=os.path.getmtime, reverse=True)
                return matches[0]

        escaped = glob.escape(file_name)
        patterns = [
            os.path.join(self.file_root, "*", escaped),
            os.path.join(self.file_root, "*", f"*{escaped}"),
            os.path.join(self.file_root, "*", f"{escaped}*"),
            os.path.join(self.file_root, "*", f"*{escaped}*"),
        ]
        for pattern in patterns:
            matches = [path for path in glob.glob(pattern) if os.path.isfile(path)]
            if matches:
                matches.sort(key=os.path.getmtime, reverse=True)
                return matches[0]

        return None

    def resolve(self, appmsg_meta):
        """
        Resolve a type=49 file message into export metadata.

        Returns a dict even when the local file is missing so the caller can
        render attachment metadata consistently.
        """
        if not appmsg_meta or appmsg_meta.get("subtype") != APPMSG_FILE:
            return None

        file_name = appmsg_meta.get("file_name", "")
        file_md5 = appmsg_meta.get("file_md5", "")
        if not file_name:
            return None

        cache_key = file_md5 or file_name
        if cache_key in self._cache:
            return self._cache[cache_key]

        local_path = self._find_file(file_md5, file_name)
        result = {
            "file_name": file_name,
            "file_ext": appmsg_meta.get("file_ext", ""),
            "file_size": appmsg_meta.get("file_size", 0),
            "file_md5": file_md5,
            "copied": False,
            "path": None,
            "local_path": local_path,
            "error": None,
        }

        if local_path and os.path.exists(local_path):
            safe_name = re.sub(r'[\\/:*?"<>|]', "_", file_name)
            dest = os.path.join(self.file_dir, safe_name)
            if os.path.exists(dest):
                base, ext = os.path.splitext(safe_name)
                suffix = file_md5[:8] if file_md5 else "copy"
                dest = os.path.join(self.file_dir, f"{base}_{suffix}{ext}")
            try:
                shutil.copy2(local_path, dest)
                result["path"] = dest
                result["copied"] = True
            except (OSError, shutil.SameFileError) as exc:
                result["error"] = str(exc)
                self._errors.append(
                    {
                        "file_name": file_name,
                        "file_md5": file_md5,
                        "file_size": result["file_size"],
                        "local_path": local_path,
                        "error": str(exc),
                    }
                )
        else:
            self._missing.append(
                {
                    "file_name": file_name,
                    "file_md5": file_md5,
                    "file_size": result["file_size"],
                }
            )

        self._cache[cache_key] = result
        return result

    def save_missing_report(self, output_dir):
        """Write unresolved attachment details to missing_attachments.json."""
        if not self._missing and not self._errors:
            return None

        path = os.path.join(output_dir, "missing_attachments.json")
        payload = {
            "description": "以下文件消息未能成功导出。",
            "missing_count": len(self._missing),
            "error_count": len(self._errors),
            "files": self._missing,
            "copy_errors": self._errors,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return path

    @property
    def stats(self):
        copied = sum(1 for value in self._cache.values() if value and value.get("copied"))
        missing = len(self._missing)
        errors = len(self._errors)
        return {
            "total": len(self._cache),
            "copied": copied,
            "missing": missing,
            "errors": errors,
        }
