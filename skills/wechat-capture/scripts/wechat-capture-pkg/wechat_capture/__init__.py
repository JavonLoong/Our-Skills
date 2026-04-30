# -*- coding: utf-8 -*-
"""
wechat-capture — Export WeChat chat history with zero reverse-engineering.

Two modes:
  - screenshot: Auto-scroll and capture the WeChat window (zero intrusion)
  - database: Read from decrypted local databases (fast and structured)

Usage as a library:
    from wechat_capture import screenshot_export, database_export

    # Screenshot mode
    result = screenshot_export("联系人名")

    # Database mode
    result = database_export("联系人名", decrypted_dir="/path/to/decrypted")
"""

__version__ = "0.7.0"

def screenshot_export(*args, **kwargs):
    from .screenshot import export

    return export(*args, **kwargs)


def database_export(*args, **kwargs):
    from .database import export

    return export(*args, **kwargs)


def batch_export(*args, **kwargs):
    from .database import batch_export as _batch_export

    return _batch_export(*args, **kwargs)


def list_contacts(*args, **kwargs):
    from .database import list_contacts as _list_contacts

    return _list_contacts(*args, **kwargs)

__all__ = ["screenshot_export", "database_export", "batch_export", "list_contacts"]
