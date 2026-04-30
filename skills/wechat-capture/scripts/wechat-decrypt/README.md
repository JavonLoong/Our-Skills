# WeChat 4.x Database Decryptor

这个目录是 `wechat-capture` skill 随仓库打包的精简版 `wechat-decrypt` 工具链。

## 当前打包范围

- 已包含：Windows / Linux 的 Python 密钥扫描脚本、数据库解密脚本、图片 AES key 单次提取脚本。
- 未包含：`mcp_server.py`、`monitor_web.py`、`monitor.py`、`find_image_key_monitor.py`、`find_all_keys_macos.c`。
- 因此本仓库里的 `python main.py` 与 `python main.py decrypt` 都只执行“提取密钥 + 解密数据库”。

## 支持情况

- Windows：支持内置 Python 扫描器。
- Linux：支持内置 Python 扫描器。
- macOS：本仓库不提供可直接运行的扫描器；如果你需要 macOS 路径，请改用仓库外的独立 C 扫描器后再配合 `decrypt_db.py`。

## 依赖

```bash
pip install -r requirements.txt
```

Windows 读取进程内存通常需要管理员权限。

Linux 读取 `/proc/<pid>/mem` 通常需要 `root` 或 `CAP_SYS_PTRACE`。

## 快速开始

```bash
# Windows
python main.py

# Linux
python3 main.py decrypt
```

首次运行会：

1. 自动检测 `db_dir`
2. 生成或读取 `config.json`
3. 扫描运行中的微信进程提取密钥
4. 将数据库解密到 `decrypted/`

## 手动配置

如果自动检测失败，可以手动创建 `config.json`：

```json
{
  "db_dir": "D:\\xwechat_files\\your_wxid\\db_storage",
  "keys_file": "all_keys.json",
  "decrypted_dir": "decrypted",
  "wechat_process": "Weixin.exe"
}
```

Linux 示例：

```json
{
  "db_dir": "/home/yourname/Documents/xwechat_files/your_wxid/db_storage",
  "keys_file": "all_keys.json",
  "decrypted_dir": "decrypted",
  "wechat_process": "wechat"
}
```

`db_dir` 指向加密数据库目录 `.../db_storage`，其同级目录通常还会包含 `msg/attach` 等附件目录。

## 图片 AES key

2025-08 之后的部分图片 `.dat` 会使用 V2 格式，需要额外的 AES key。

当前打包副本只包含单次提取脚本：

```bash
python find_image_key.py
```

使用前先在微信里点开几张图片，让密钥进入进程内存。脚本会把结果写回 `config.json` 的 `image_aes_key` / `image_xor_key`。

持续监控版 `find_image_key_monitor.py` 不在本仓库里，因此 README 不再建议调用它。

## 主要文件

| File | Purpose |
| --- | --- |
| `main.py` | Bundled entrypoint: extract keys and decrypt databases |
| `config.py` | Load or auto-detect `config.json` |
| `find_all_keys.py` | Dispatch to Windows / Linux scanner |
| `find_all_keys_windows.py` | Windows memory scanner |
| `find_all_keys_linux.py` | Linux memory scanner |
| `decrypt_db.py` | Offline database decryption |
| `find_image_key.py` | One-shot image AES key extraction |

## 不再适用的上游说明

如果你在别处看到以下入口，请不要直接照抄到这个仓库副本里：

- `mcp_server.py`
- `monitor_web.py`
- `monitor.py`
- `find_image_key_monitor.py`
- `find_all_keys_macos.c`

这些文件没有随当前 skill 打包，直接运行会报“文件不存在”。
