#!/usr/bin/env python3
"""FX30 RAM-only interactive entry.

Everything here is either read-only or RAM-only/reversible: nothing in this
file writes PDT settings flash, firmware images, or SD-card deployments.
Persistent modifications (PDT/burst/RAW writes, firmware patches, Pilot)
live in fx30_flash.py.
"""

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


FEATURE_ITEMS = [
    {
        "num": 1, "group": "OG 功能", "subgroup": None,
        "command": "OG: plan",
        "description": "查看 open gate 实现方式、版本边界和安全步骤。",
        "notice": "只显示流程和边界，不连接相机。",
        "script": "fx30_open_gate.py", "args": ["plan"],
    },
    {
        "num": 2, "group": "OG 功能", "subgroup": None,
        "command": "OG: check",
        "description": "只读检查 open gate 内存补丁状态。",
        "notice": "连接相机并读取状态。不写内存，不写 PDT，不写固件。",
        "script": "fx30_open_gate.py", "args": ["check"],
    },
    {
        "num": 3, "group": "OG 功能", "subgroup": None,
        "command": "OG: dump",
        "description": "只读导出传感器、编码器和屏幕状态。",
        "notice": "连接相机并读取状态。不写内存，不写 PDT，不写固件。",
        "script": "fx30_open_gate.py", "args": ["dump"],
    },
    {
        "num": 4, "group": "OG 功能", "subgroup": None,
        "command": "OG: apply --dry-run",
        "description": "模拟 4K open gate 补丁流程，不写入相机。",
        "notice": "本地模拟公开 kit 的步骤和 guard，不连接相机。",
        "script": "fx30_open_gate.py", "args": ["apply", "--dry-run"],
    },
    {
        "num": 5, "group": "OG 功能", "subgroup": None,
        "command": "OG: apply",
        "description": "写入 4K open gate RAM 补丁。",
        "notice": "高风险 RAM 写入。公开 kit 只支持 FX30 6.01；拔电池 10 秒恢复。执行前相机设为 XAVC S 4K 24p/25p，保持开机。",
        "script": "fx30_open_gate.py", "args": ["apply", "--yes"],
    },
    {
        "num": 6, "group": "OG 功能", "subgroup": None,
        "command": "OG: putback",
        "description": "撤销 open gate RAM 补丁。",
        "notice": "写入 RAM 回滚值。执行过程中相机保持开机；拔电池 10 秒也可恢复 stock。",
        "script": "fx30_open_gate.py", "args": ["putback", "--yes"],
    },
]

FEATURE_BY_ID = {str(item["num"]): item for item in FEATURE_ITEMS}


def execute(choice):
    item = FEATURE_BY_ID.get(choice)
    if item is None:
        print("无效选择。")
        input("按回车继续。")
        return
    action = f'{item["command"]} --- {item["description"]}'
    if confirm_execution(action, item["notice"]):
        core.run_tool(item["script"], item["args"])
        input("\n按回车返回。")


def print_feature_row(number, command, description):
    print(f" {number:2d}. {command:<36} --- {description}")


def feature_menu():
    while True:
        clear_screen()
        print("=" * 64)
        print("功能解锁（RAM-only / 只读）")
        print("=" * 64)
        print("提醒：RAM 补丁会写相机内存；拔电池 10 秒恢复；只在支持版本执行。")
        print("持久化修改（PDT/固件/Pilot）已移至 fx30_flash.py。")
        print("-" * 64)

        for item in FEATURE_ITEMS:
            print_feature_row(item["num"], item["command"], item["description"])

        print("  0. 返回")

        choice = input("输入数字: ").strip()
        if choice == "0":
            return
        execute(choice)


def menu():
    while True:
        clear_screen()
        print("=" * 64)
        print("FX30（RAM-only / 可逆）")
        print("=" * 64)
        print("  1. 下载 Zadig")
        print("  2. 检查环境")
        print("  3. 功能解锁")
        print("  4. 卸载 libusbK")
        print("  0. 关闭")
        print("-" * 64)
        print("持久化修改（PDT/固件/Pilot）：python3 fx30_flash.py")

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
