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
    if choice == "16":
        snapshot = core.choose_snapshot()
        if snapshot is None:
            input("按回车返回。")
            return
        action = "PDT: restore --- 恢复之前保存的相机设置快照"
        notice = f"写入完整快照：{snapshot}。执行前会保存当前状态。"
        if confirm_execution(action, notice):
            core.run_tool("pdt_lossless_raw.py", ["restore", str(snapshot), "--yes"])
            input("\n按回车返回。")
        return

    if choice in ("17", "18", "19"):
        print("\n该功能未开放。")
        input("按回车返回。")
        return

    actions = {
        "15": (
            "PDT: inspect-probe --- 查看相机 PDT 设置状态和已知功能开关",
            "连接相机并读取 PDT。不写 PDT。",
            lambda: core.run_tool("pdt_inspect.py", ["probe"]),
        ),
        "3": (
            "BURST: probe --- 查看当前拍摄驱动模式",
            "连接相机并读取当前状态。不写 PDT。",
            lambda: core.run_tool("fx30_burst_write.py", ["probe"]),
        ),
        "4": (
            "BURST: burst --dry-run --- 预览开启隐藏连拍",
            "连接相机并计算差异。不写 PDT。",
            lambda: core.run_tool("fx30_burst_write.py", ["burst", "--dry-run"]),
        ),
        "1": (
            "BURST: burst --- 开启隐藏连拍",
            "写入 PDT。执行前会自动保存完整快照。",
            lambda: core.run_tool("fx30_burst_write.py", ["burst", "--yes"]),
        ),
        "2": (
            "BURST: single --- 关闭隐藏连拍，恢复单张拍摄",
            "写入 PDT 回滚值。执行前会自动保存完整快照。",
            lambda: core.run_tool("fx30_burst_write.py", ["single", "--yes"]),
        ),
        "5": (
            "BURST: speed-priority --dry-run --- 预览速度优先连拍",
            "连接相机并计算差异。不写 PDT。该模式是未验证实验项。",
            lambda: core.run_tool("fx30_burst_write.py", ["speed-priority", "--dry-run", "--experimental"]),
        ),
        "6": (
            "BURST: speed-priority --- 开启速度优先连拍",
            "写入 PDT。执行前会自动保存完整快照。该模式是未验证实验项。",
            lambda: core.run_tool("fx30_burst_write.py", ["speed-priority", "--yes", "--experimental"]),
        ),
        "7": (
            "BURST: raw-burst --dry-run --- 预览 RAW 连拍",
            "连接相机并计算差异。不写 PDT。该模式是未验证实验项。",
            lambda: core.run_tool("fx30_burst_write.py", ["raw-burst", "--dry-run", "--experimental"]),
        ),
        "8": (
            "BURST: raw-burst --- 开启 RAW 连拍",
            "写入 PDT。执行前会自动保存完整快照。该模式是未验证实验项。",
            lambda: core.run_tool("fx30_burst_write.py", ["raw-burst", "--yes", "--experimental"]),
        ),
        "9": (
            "BURST: burst-self2 --dry-run --- 预览 2 秒连续自拍",
            "连接相机并计算差异。不写 PDT。该模式是未验证实验项。",
            lambda: core.run_tool("fx30_burst_write.py", ["burst-self2", "--dry-run", "--experimental"]),
        ),
        "10": (
            "BURST: burst-self2 --- 开启 2 秒连续自拍",
            "写入 PDT。执行前会自动保存完整快照。该模式是未验证实验项。",
            lambda: core.run_tool("fx30_burst_write.py", ["burst-self2", "--yes", "--experimental"]),
        ),
        "11": (
            "RAW: probe --- 查看当前 RAW 文件类型状态",
            "连接相机并读取当前状态。不写 PDT。",
            lambda: core.run_tool("pdt_lossless_raw.py", ["probe"]),
        ),
        "12": (
            "RAW: write-lossless --dry-run --- 预览开启无损压缩 RAW",
            "连接相机并计算差异。不写 PDT。",
            lambda: core.run_tool("pdt_lossless_raw.py", ["write-lossless", "--dry-run"]),
        ),
        "13": (
            "RAW: write-lossless --- 开启无损压缩 RAW",
            "写入 PDT。执行前会自动保存完整快照。",
            lambda: core.run_tool("pdt_lossless_raw.py", ["write-lossless", "--yes"]),
        ),
        "14": (
            "RAW: write-compressed --- 关闭无损压缩 RAW，恢复默认压缩 RAW",
            "写入 PDT 回滚值。执行前会自动保存完整快照。",
            lambda: core.run_tool("pdt_lossless_raw.py", ["write-compressed", "--yes"]),
        ),
    }

    item = actions.get(choice)
    if item is None:
        print("无效选择。")
        input("按回车继续。")
        return
    action, notice, run = item
    if confirm_execution(action, notice):
        run()
        input("\n按回车返回。")


def print_feature_row(number, command, description):
    print(f" {number:2d}. {command:<36} --- {description}")


def feature_menu():
    while True:
        clear_screen()
        print("=" * 64)
        print("功能解锁")
        print("=" * 64)
        print("PDT 注入")
        print_feature_row(1, "BURST: burst", "开启隐藏连拍。")
        print_feature_row(2, "BURST: single", "关闭隐藏连拍，恢复单张拍摄。")
        print("-" * 64)
        print("连拍菜单")
        print_feature_row(3, "BURST: probe", "查看当前拍摄驱动模式。")
        print_feature_row(4, "BURST: burst --dry-run", "预览开启隐藏连拍的结果，不会修改相机。")
        print_feature_row(5, "BURST: speed-priority --dry-run", "预览速度优先连拍，不会修改相机。")
        print_feature_row(6, "BURST: speed-priority", "开启速度优先连拍。")
        print_feature_row(7, "BURST: raw-burst --dry-run", "预览 RAW 连拍，不会修改相机。")
        print_feature_row(8, "BURST: raw-burst", "开启 RAW 连拍。")
        print_feature_row(9, "BURST: burst-self2 --dry-run", "预览 2 秒连续自拍，不会修改相机。")
        print_feature_row(10, "BURST: burst-self2", "开启 2 秒连续自拍。")
        print("-" * 64)
        print("RAW 菜单")
        print_feature_row(11, "RAW: probe", "查看当前 RAW 文件类型状态。")
        print_feature_row(12, "RAW: write-lossless --dry-run", "预览开启无损压缩 RAW 的结果，不会修改相机。")
        print_feature_row(13, "RAW: write-lossless", "开启无损压缩 RAW。")
        print_feature_row(14, "RAW: write-compressed", "关闭无损压缩 RAW，恢复默认压缩 RAW。")
        print("-" * 64)
        print("PDT 工具")
        print_feature_row(15, "PDT: inspect-probe", "查看相机 PDT 设置状态和已知功能开关。")
        print_feature_row(16, "PDT: restore", "恢复之前保存的相机设置快照。")
        print("-" * 64)
        print("固件解锁（未开放）")
        print(" 17. Open gate")
        print(" 18. Pixel shift")
        print(" 19. XAVC HS 8K")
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
