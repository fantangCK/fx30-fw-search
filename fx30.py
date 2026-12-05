#!/usr/bin/env python3
"""FX30 Python interactive entry."""

import hashlib
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import fx30_tool as core


def clear_screen():
    if sys.stdout.isatty():
        os.system("cls" if os.name == "nt" else "clear")


def confirm_execution(action, notice):
    clear_screen()
    print("注意")
    print("-" * 64)
    print(notice)
    print(f"操作：{action}")
    answer = input("输入 YES/Y（不区分大小写）确认执行，其他输入取消: ").strip().lower()
    if answer not in ("yes", "y"):
        print("已取消。")
        input("按回车返回。")
        return False
    return True

ZADIG_URL = "https://github.com/pbatard/libwdi/releases/download/v1.5.1/zadig-2.9.exe"
ZADIG_SHA256 = "4ecaa95df3da3621486a043aef8b3050b8bafe7c901402871e816229ef82039b"
ZADIG_FILE = ROOT / "tools" / "zadig-2.9.exe"


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_zadig():
    if ZADIG_FILE.is_file() and sha256_file(ZADIG_FILE) == ZADIG_SHA256:
        print(f"Zadig 已存在: {ZADIG_FILE}")
        input("\n按回车返回。")
        return

    print(f"下载: {ZADIG_URL}")
    print(f"保存: {ZADIG_FILE}")
    try:
        with urllib.request.urlopen(ZADIG_URL, timeout=60) as response, open(ZADIG_FILE, "wb") as handle:
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                handle.write(chunk)
    except Exception as exc:
        print(f"下载失败: {exc}")
        input("\n按回车返回。")
        return

    digest = sha256_file(ZADIG_FILE)
    if digest != ZADIG_SHA256:
        try:
            ZADIG_FILE.unlink()
        except OSError:
            pass
        print("下载文件校验失败，已删除。")
    else:
        print(f"下载完成: {ZADIG_FILE}")
    input("\n按回车返回。")


def uninstall_libusbk():
    if os.name != "nt":
        print("\nlibusbK 卸载脚本只支持 Windows。")
        input("按回车返回。")
        return
    script = ROOT / "tools" / "uninstall-libusbk.ps1"
    core.run([
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        "-Execute",
        "-Force",
    ])
    input("\n按回车返回。")


def execute(choice):
    actions = {
        "1": (
            "RAW：只读检查 / 保存 mem1 快照",
            "连接相机并读取当前状态。不写 PDT。",
            lambda: core.run_tool("pdt_lossless_raw.py", ["probe"]),
        ),
        "2": (
            "RAW：lossless dry-run",
            "连接相机并计算差异。不写 PDT。",
            lambda: core.run_tool("pdt_lossless_raw.py", ["write-lossless", "--dry-run"]),
        ),
        "3": (
            "RAW：写入 lossless",
            "写入 PDT。执行前会自动保存完整快照。",
            lambda: core.run_tool("pdt_lossless_raw.py", ["write-lossless", "--yes"]),
        ),
        "4": (
            "RAW：回滚 compressed",
            "写入 PDT 回滚值。执行前会自动保存完整快照。",
            lambda: core.run_tool("pdt_lossless_raw.py", ["write-compressed", "--yes"]),
        ),
        "5": (
            "连拍：只读检查",
            "连接相机并读取当前状态。不写 PDT。",
            lambda: core.run_tool("fx30_burst_write.py", ["probe"]),
        ),
        "6": (
            "连拍：burst dry-run",
            "连接相机并计算差异。不写 PDT。",
            lambda: core.run_tool("fx30_burst_write.py", ["burst", "--dry-run"]),
        ),
        "7": (
            "连拍：写入隐藏 burst",
            "写入 PDT。执行前会自动保存完整快照。",
            lambda: core.run_tool("fx30_burst_write.py", ["burst", "--yes"]),
        ),
        "8": (
            "连拍：回滚 single",
            "写入 PDT 回滚值。执行前会自动保存完整快照。",
            lambda: core.run_tool("fx30_burst_write.py", ["single", "--yes"]),
        ),
        "9": (
            "PDT：结构 / 功能属性检查",
            "连接相机并读取 PDT。不写 PDT。",
            lambda: core.run_tool("pdt_inspect.py", ["probe"]),
        ),
    }

    if choice == "10":
        snapshot = core.choose_snapshot()
        if snapshot is None:
            return
        action = "恢复完整 PDT 快照"
        notice = f"写入完整快照：{snapshot}。执行前会保存当前状态。"
        if confirm_execution(action, notice):
            core.run_tool("pdt_lossless_raw.py", ["restore", str(snapshot), "--yes"])
            input("\n按回车返回。")
        return

    if choice in ("11", "12", "13"):
        print("\n该功能未开放。")
        input("按回车返回。")
        return

    item = actions.get(choice)
    if item is None:
        print("无效选择。")
        input("按回车继续。")
        return
    action, notice, run = item
    if confirm_execution(action, notice):
        run()
        input("\n按回车返回。")


def feature_menu():
    while True:
        clear_screen()
        print("=" * 64)
        print("功能解锁")
        print("=" * 64)
        print("PDT 注入")
        print("  1. RAW：只读检查 / 保存 mem1 快照")
        print("  2. RAW：lossless dry-run")
        print("  3. RAW：写入 lossless")
        print("  4. RAW：回滚 compressed")
        print("  5. 连拍：只读检查")
        print("  6. 连拍：burst dry-run")
        print("  7. 连拍：写入隐藏 burst")
        print("  8. 连拍：回滚 single")
        print("  9. PDT：结构 / 功能属性检查")
        print(" 10. 恢复完整 PDT 快照")
        print("-" * 64)
        print("固件解锁")
        print(" 11. Open gate")
        print(" 12. Pixel shift")
        print(" 13. XAVC HS 8K")
        print("  0. 返回")

        choice = input("输入数字: ").strip()
        if choice == "0":
            return
        execute(choice)


def menu():
    while True:
        clear_screen()
        print("=" * 64)
        print("FX30")
        print("=" * 64)
        print("  1. 检查环境")
        print("  2. 功能解锁")
        print("  3. 下载 Zadig")
        print("  4. 卸载 libusbK")
        print("  0. 关闭")

        choice = input("输入数字: ").strip()
        if choice == "1":
            if confirm_execution("检查环境", "检查本机 Python、PMCA、USB 环境和相机连接状态。"):
                core.run_env_check()
                input("\n按回车返回。")
        elif choice == "2":
            feature_menu()
        elif choice == "3":
            if confirm_execution("下载 Zadig", "从官方发布页下载 zadig-2.9.exe 到 tools 目录。"):
                download_zadig()
        elif choice == "4":
            if confirm_execution("卸载 libusbK", "需要管理员 PowerShell。脚本会删除检测到的 libusbK 驱动包。"):
                uninstall_libusbk()
        elif choice == "0":
            return 0
        else:
            print("无效选择。")
            input("按回车继续。")


def main():
    try:
        core.prepare(Path(__file__).resolve())
        return menu()
    except KeyboardInterrupt:
        print("\n已退出。")
        return 130
    except Exception as exc:
        print(f"[FAIL] {exc}", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
