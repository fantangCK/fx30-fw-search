#!/usr/bin/env python3
"""FX30 Python interactive entry."""

import os
import sys
import webbrowser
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

ZADIG_PAGE = "https://zadig.akeo.ie/"


def download_zadig():
    webbrowser.open(ZADIG_PAGE)
    print("已打开 Zadig 官方下载页。")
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
            "RAW: probe --- 连接相机，读取当前 RAW 设置，并保存一份 mem1 PDT 快照；不会修改相机。",
            "连接相机并读取当前状态。不写 PDT。",
            lambda: core.run_tool("pdt_lossless_raw.py", ["probe"]),
        ),
        "2": (
            "RAW: write-lossless --dry-run --- 连接相机并计算写入 lossless 前会发生哪些字节变化；不会写入 PDT，也不会修改相机。",
            "连接相机并计算差异。不写 PDT。",
            lambda: core.run_tool("pdt_lossless_raw.py", ["write-lossless", "--dry-run"]),
        ),
        "3": (
            "RAW: write-lossless --- 把当前生效的 RAW 类型写入为 lossless；执行前会自动保存完整 PDT 快照。",
            "写入 PDT。执行前会自动保存完整快照。",
            lambda: core.run_tool("pdt_lossless_raw.py", ["write-lossless", "--yes"]),
        ),
        "4": (
            "RAW: write-compressed --- 把当前生效的 RAW 类型回滚为 compressed；执行前会自动保存完整 PDT 快照。",
            "写入 PDT 回滚值。执行前会自动保存完整快照。",
            lambda: core.run_tool("pdt_lossless_raw.py", ["write-compressed", "--yes"]),
        ),
        "5": (
            "BURST: probe --- 连接相机，读取当前驱动模式字段，并保存一份 mem1 PDT 快照；不会修改相机。",
            "连接相机并读取当前状态。不写 PDT。",
            lambda: core.run_tool("fx30_burst_write.py", ["probe"]),
        ),
        "6": (
            "BURST: burst --dry-run --- 连接相机并计算开启隐藏连拍前会发生哪些字节变化；不会写入 PDT，也不会修改相机。",
            "连接相机并计算差异。不写 PDT。",
            lambda: core.run_tool("fx30_burst_write.py", ["burst", "--dry-run"]),
        ),
        "7": (
            "BURST: burst --- 成对写入驱动模式字段，开启隐藏连拍；执行前会自动保存完整 PDT 快照。",
            "写入 PDT。执行前会自动保存完整快照。",
            lambda: core.run_tool("fx30_burst_write.py", ["burst", "--yes"]),
        ),
        "8": (
            "BURST: single --- 成对写入驱动模式回滚字段，恢复单张拍摄；执行前会自动保存完整 PDT 快照。",
            "写入 PDT 回滚值。执行前会自动保存完整快照。",
            lambda: core.run_tool("fx30_burst_write.py", ["single", "--yes"]),
        ),
        "9": (
            "PDT: inspect-probe --- 连接相机，读取 PDT 结构、校验和以及已知功能属性；不会修改相机。",
            "连接相机并读取 PDT。不写 PDT。",
            lambda: core.run_tool("pdt_inspect.py", ["probe"]),
        ),
    }

    if choice == "10":
        snapshot = core.choose_snapshot()
        if snapshot is None:
            return
        action = "PDT: restore --- 写入用户选择的完整 PDT 快照；执行前会保存当前相机状态。"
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
        print("  1. RAW: probe --- 连接相机，读取当前 RAW 设置，并保存一份 mem1 PDT 快照；不会修改相机。")
        print("  2. RAW: write-lossless --dry-run --- 连接相机并计算写入 lossless 前会发生哪些字节变化；不会写入 PDT，也不会修改相机。")
        print("  3. RAW: write-lossless --- 把当前生效的 RAW 类型写入为 lossless；执行前会自动保存完整 PDT 快照。")
        print("  4. RAW: write-compressed --- 把当前生效的 RAW 类型回滚为 compressed；执行前会自动保存完整 PDT 快照。")
        print("  5. BURST: probe --- 连接相机，读取当前驱动模式字段，并保存一份 mem1 PDT 快照；不会修改相机。")
        print("  6. BURST: burst --dry-run --- 连接相机并计算开启隐藏连拍前会发生哪些字节变化；不会写入 PDT，也不会修改相机。")
        print("  7. BURST: burst --- 成对写入驱动模式字段，开启隐藏连拍；执行前会自动保存完整 PDT 快照。")
        print("  8. BURST: single --- 成对写入驱动模式回滚字段，恢复单张拍摄；执行前会自动保存完整 PDT 快照。")
        print("  9. PDT: inspect-probe --- 连接相机，读取 PDT 结构、校验和以及已知功能属性；不会修改相机。")
        print(" 10. PDT: restore --- 写入用户选择的完整 PDT 快照；执行前会保存当前相机状态。")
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
        print("  1. 下载 Zadig")
        print("  2. 检查环境")
        print("  3. 功能解锁")
        print("  4. 卸载 libusbK")
        print("  0. 关闭")

        choice = input("输入数字: ").strip()
        if choice == "1":
            if confirm_execution("下载 Zadig", "打开 Zadig 官方下载页。请在浏览器里自行下载。"):
                download_zadig()
        elif choice == "2":
            if confirm_execution("检查环境", "检查本机 Python、PMCA、USB 环境和相机连接状态。"):
                core.run_env_check()
                input("\n按回车返回。")
        elif choice == "3":
            feature_menu()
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
