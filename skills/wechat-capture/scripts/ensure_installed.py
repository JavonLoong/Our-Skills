# -*- coding: utf-8 -*-
"""检查 wechat-capture 是否已安装且来自当前 skill 内置包，不匹配则重装。"""

import argparse
import os
import subprocess
import sys


SUPPORTED_EXTRAS = {"database", "voice", "ai", "all"}
DEFAULT_EXTRAS = ("database",)


def _enable_utf8_stdio():
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


def _get_bundled_version(bundled_pkg):
    """从 pyproject.toml 读取内置包声明的版本号"""
    toml = os.path.join(bundled_pkg, "pyproject.toml")
    if not os.path.exists(toml):
        return None
    try:
        with open(toml, encoding="utf-8") as f:
            for line in f:
                if line.strip().startswith("version"):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        pass
    return None


def _find_bundled_pkg():
    """定位 skill 内置安装包（完全自包含，不依赖外部目录）"""
    skill_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    bundled_pkg = os.path.join(skill_dir, "scripts", "wechat-capture-pkg")
    if os.path.isdir(bundled_pkg):
        return bundled_pkg
    return None


def _parse_extras(raw_value):
    extras = set(DEFAULT_EXTRAS)
    if not raw_value:
        return tuple(sorted(extras))

    for item in raw_value.split(","):
        extra = item.strip().lower()
        if not extra:
            continue
        if extra not in SUPPORTED_EXTRAS:
            raise ValueError(
                f"不支持的 extra: {extra}；可选值: {', '.join(sorted(SUPPORTED_EXTRAS))}"
            )
        if extra == "all":
            extras.update({"database", "voice", "ai"})
        else:
            extras.add(extra)
    return tuple(sorted(extras))


def _editable_target(bundled_pkg, extras):
    suffix = f"[{','.join(extras)}]" if extras else ""
    return f"{bundled_pkg}{suffix}"


def _install(bundled_pkg, extras):
    """执行 pip install"""
    target = _editable_target(bundled_pkg, extras)
    print(f"[wechat-capture] 正在从 {target} 安装...")
    result = subprocess.run(
        [sys.executable, "-m", "pip", "install", "-e", target],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(f"[wechat-capture] ❌ 安装失败:\n{result.stderr}")
        return 1
    print(f"[wechat-capture] ✅ 安装成功 (extras: {', '.join(extras)})")
    return 0


def _parse_args():
    parser = argparse.ArgumentParser(
        description="Ensure the bundled wechat-capture package is installed from this skill."
    )
    parser.add_argument(
        "--extras",
        default="database",
        help="逗号分隔的可选依赖：database,voice,ai,all。默认 database。",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="即使版本和来源一致也重新安装。",
    )
    return parser.parse_args()


def main():
    _enable_utf8_stdio()
    args = _parse_args()
    try:
        extras = _parse_extras(args.extras)
    except ValueError as exc:
        print(f"[wechat-capture] ❌ {exc}")
        return 2

    bundled_pkg = _find_bundled_pkg()
    if not bundled_pkg:
        print("[wechat-capture] ❌ 未找到安装包")
        return 1

    bundled_version = _get_bundled_version(bundled_pkg)

    try:
        import wechat_capture  # noqa: F401

        installed_version = getattr(wechat_capture, "__version__", None)
        installed_path = os.path.dirname(os.path.abspath(wechat_capture.__file__))
        bundled_src = os.path.normcase(
            os.path.normpath(os.path.join(bundled_pkg, "wechat_capture"))
        )
        installed_norm = os.path.normcase(os.path.normpath(installed_path))

        version_mismatch = bundled_version and installed_version != bundled_version
        source_mismatch = installed_norm != bundled_src

        if args.force or version_mismatch or source_mismatch:
            reason = []
            if args.force:
                reason.append("用户请求 --force")
            if version_mismatch:
                reason.append(f"版本 {installed_version} ≠ {bundled_version}")
            if source_mismatch:
                reason.append(f"来源 {installed_path} ≠ {bundled_src}")
            print(f"[wechat-capture] ⚠️ 需要重新安装: {', '.join(reason)}")
            return _install(bundled_pkg, extras)

        if extras != DEFAULT_EXTRAS:
            print(
                "[wechat-capture] ✅ 已安装内置版本，继续补装可选依赖: "
                f"{', '.join(extras)}"
            )
            return _install(bundled_pkg, extras)

        print(f"[wechat-capture] ✅ 已安装 v{installed_version} (来源: {installed_path})")
        return 0

    except ImportError:
        return _install(bundled_pkg, extras)


if __name__ == "__main__":
    sys.exit(main())
