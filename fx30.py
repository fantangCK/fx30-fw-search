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


FEATURE_ITEMS = [
    {
        "num": 1, "group": "PDT 注入", "subgroup": None,
        "command": "PDT: inspect-probe",
        "description": "查看相机 PDT 设置状态和已知功能开关。",
        "notice": "连接相机并读取 PDT。不写 PDT。",
        "script": "pdt_inspect.py", "args": ["probe"],
    },
    {
        "num": 2, "group": "PDT 注入", "subgroup": None,
        "command": "PDT: restore",
        "description": "恢复之前保存的相机设置快照。",
        "notice": "写入完整快照。执行前会保存当前状态。",
        "script": "pdt_lossless_raw.py", "args": ["restore"],
    },
    {
        "num": 3, "group": "PDT 注入", "subgroup": "连拍菜单",
        "command": "BURST: probe",
        "description": "查看当前拍摄驱动模式。",
        "notice": "连接相机并读取当前状态。不写 PDT。",
        "script": "fx30_burst_write.py", "args": ["probe"],
    },
    {
        "num": 4, "group": "PDT 注入", "subgroup": "连拍菜单",
        "command": "BURST: burst --dry-run",
        "description": "预览开启隐藏连拍的结果，不会修改相机。",
        "notice": "连接相机并计算差异。不写 PDT。",
        "script": "fx30_burst_write.py", "args": ["burst", "--dry-run"],
    },
    {
        "num": 5, "group": "PDT 注入", "subgroup": "连拍菜单",
        "command": "BURST: burst",
        "description": "开启隐藏连拍。",
        "notice": "写入 PDT。执行前会自动保存完整快照。",
        "script": "fx30_burst_write.py", "args": ["burst", "--yes"],
    },
    {
        "num": 6, "group": "PDT 注入", "subgroup": "连拍菜单",
        "command": "BURST: single",
        "description": "关闭隐藏连拍，恢复单张拍摄。",
        "notice": "写入 PDT 回滚值。执行前会自动保存完整快照。",
        "script": "fx30_burst_write.py", "args": ["single", "--yes"],
    },
    {
        "num": 7, "group": "PDT 注入", "subgroup": "连拍菜单",
        "command": "BURST: timer2 --dry-run",
        "description": "预览 2 秒自拍定时，不会修改相机。",
        "notice": "连接相机并计算差异。不写 PDT。",
        "script": "fx30_burst_write.py", "args": ["timer2", "--dry-run"],
    },
    {
        "num": 8, "group": "PDT 注入", "subgroup": "连拍菜单",
        "command": "BURST: timer2",
        "description": "开启 2 秒自拍定时。",
        "notice": "写入 PDT。执行前会自动保存完整快照。",
        "script": "fx30_burst_write.py", "args": ["timer2", "--yes"],
    },
    {
        "num": 9, "group": "PDT 注入", "subgroup": "连拍菜单",
        "command": "BURST: speed-priority --dry-run",
        "description": "预览速度优先连拍，不会修改相机。",
        "notice": "连接相机并计算差异。不写 PDT。该模式是未验证实验项。",
        "script": "fx30_burst_write.py", "args": ["speed-priority", "--dry-run", "--experimental"],
    },
    {
        "num": 10, "group": "PDT 注入", "subgroup": "连拍菜单",
        "command": "BURST: speed-priority",
        "description": "开启速度优先连拍。",
        "notice": "写入 PDT。执行前会自动保存完整快照。该模式是未验证实验项。",
        "script": "fx30_burst_write.py", "args": ["speed-priority", "--yes", "--experimental"],
    },
    {
        "num": 11, "group": "PDT 注入", "subgroup": "连拍菜单",
        "command": "BURST: raw-burst --dry-run",
        "description": "预览 RAW 连拍，不会修改相机。",
        "notice": "连接相机并计算差异。不写 PDT。该模式是未验证实验项。",
        "script": "fx30_burst_write.py", "args": ["raw-burst", "--dry-run", "--experimental"],
    },
    {
        "num": 12, "group": "PDT 注入", "subgroup": "连拍菜单",
        "command": "BURST: raw-burst",
        "description": "开启 RAW 连拍。",
        "notice": "写入 PDT。执行前会自动保存完整快照。该模式是未验证实验项。",
        "script": "fx30_burst_write.py", "args": ["raw-burst", "--yes", "--experimental"],
    },
    {
        "num": 13, "group": "PDT 注入", "subgroup": "连拍菜单",
        "command": "BURST: burst-self2 --dry-run",
        "description": "预览 2 秒连续自拍，不会修改相机。",
        "notice": "连接相机并计算差异。不写 PDT。该模式是未验证实验项。",
        "script": "fx30_burst_write.py", "args": ["burst-self2", "--dry-run", "--experimental"],
    },
    {
        "num": 14, "group": "PDT 注入", "subgroup": "连拍菜单",
        "command": "BURST: burst-self2",
        "description": "开启 2 秒连续自拍。",
        "notice": "写入 PDT。执行前会自动保存完整快照。该模式是未验证实验项。",
        "script": "fx30_burst_write.py", "args": ["burst-self2", "--yes", "--experimental"],
    },
    {
        "num": 15, "group": "PDT 注入", "subgroup": "RAW 无损压缩（oracle 测定）",
        "command": "RAW: probe",
        "description": "查看当前 RAW 压缩类型（singleton 0x913a2）。",
        "notice": "连接相机并读取当前状态。不写 PDT。",
        "script": "pdt_lossless_raw.py", "args": ["probe"],
    },
    {
        "num": 16, "group": "PDT 注入", "subgroup": "RAW 无损压缩（oracle 测定）",
        "command": "RAW: write-lossless --dry-run",
        "description": "预览写入无损压缩，不会修改相机。",
        "notice": "连接相机并计算差异。不写 PDT。oracle 测定写入集=单字节 0x913a2。",
        "script": "pdt_lossless_raw.py", "args": ["write-lossless", "--dry-run"],
    },
    {
        "num": 17, "group": "PDT 注入", "subgroup": "RAW 无损压缩（oracle 测定）",
        "command": "RAW: write-lossless",
        "description": "写入无损压缩 RAW（QEMU oracle 测定的原厂写入集）。",
        "notice": "写入 PDT 单字节 0x913a2: 05->01。执行前自动保存完整快照。写后冷启动，拍一张 RAW 用 exiftool 验证编码。",
        "script": "pdt_lossless_raw.py", "args": ["write-lossless", "--yes"],
    },
    {
        "num": 18, "group": "PDT 注入", "subgroup": "RAW 无损压缩（oracle 测定）",
        "command": "RAW: write-uncompressed --dry-run",
        "description": "预览写入无压缩 RAW，不会修改相机。",
        "notice": "连接相机并计算差异。不写 PDT。实验项：oracle 未测定,值取自同一解码表。",
        "script": "pdt_lossless_raw.py", "args": ["write-uncompressed", "--dry-run"],
    },
    {
        "num": 19, "group": "PDT 注入", "subgroup": "RAW 无损压缩（oracle 测定）",
        "command": "RAW: write-uncompressed",
        "description": "写入无压缩 RAW（实验项,实机待验证）。",
        "notice": "写入 PDT 单字节 0x913a2: ->00。执行前自动保存完整快照。写后冷启动并拍 RAW 验证。",
        "script": "pdt_lossless_raw.py", "args": ["write-uncompressed", "--yes"],
    },
    {
        "num": 20, "group": "PDT 注入", "subgroup": "RAW 无损压缩（oracle 测定）",
        "command": "RAW: write-compressed",
        "description": "恢复默认压缩 RAW。",
        "notice": "写入 PDT 回滚值 01->05。执行前会自动保存完整快照。",
        "script": "pdt_lossless_raw.py", "args": ["write-compressed", "--yes"],
    },
    {
        "num": 21, "group": "固件注入", "subgroup": "高风险实验",
        "command": "FW-MENU: burst-menu-plan",
        "description": "查看连拍菜单显隐注入流程。",
        "notice": "只显示流程和边界，不修改相机。",
        "script": "firmware_menu_patch.py", "args": ["plan"],
    },
    {
        "num": 22, "group": "固件注入", "subgroup": "高风险实验",
        "command": "FW-MENU: burst-menu-patch",
        "description": "离线生成连拍菜单补丁版 appFw.so。",
        "notice": "只修改本地 appFw.so 副本，不写入相机。完整相机注入链路尚未开放。",
        "script": "firmware_menu_patch.py", "args": ["patch"],
    },
    {
        "num": 23, "group": "固件注入", "subgroup": "高风险实验",
        "command": "FW-MENU: raw-menu-plan",
        "description": "查看 RAW 设置菜单显隐研究状态。",
        "notice": "只显示研究状态和边界，不修改相机。",
        "script": "firmware_menu_patch.py", "args": ["raw-plan"],
    },
    {
        "num": 24, "group": "OG 功能", "subgroup": None,
        "command": "OG: plan",
        "description": "查看 open gate 实现方式、版本边界和安全步骤。",
        "notice": "只显示流程和边界，不连接相机。",
        "script": "fx30_open_gate.py", "args": ["plan"],
    },
    {
        "num": 25, "group": "OG 功能", "subgroup": None,
        "command": "OG: check",
        "description": "只读检查 open gate 内存补丁状态。",
        "notice": "连接相机并读取状态。不写内存，不写 PDT，不写固件。",
        "script": "fx30_open_gate.py", "args": ["check"],
    },
    {
        "num": 26, "group": "OG 功能", "subgroup": None,
        "command": "OG: dump",
        "description": "只读导出传感器、编码器和屏幕状态。",
        "notice": "连接相机并读取状态。不写内存，不写 PDT，不写固件。",
        "script": "fx30_open_gate.py", "args": ["dump"],
    },
    {
        "num": 27, "group": "OG 功能", "subgroup": None,
        "command": "OG: apply --dry-run",
        "description": "模拟 4K open gate 补丁流程，不写入相机。",
        "notice": "本地模拟公开 kit 的步骤和 guard，不连接相机。",
        "script": "fx30_open_gate.py", "args": ["apply", "--dry-run"],
    },
    {
        "num": 28, "group": "OG 功能", "subgroup": None,
        "command": "OG: apply",
        "description": "写入 4K open gate RAM 补丁。",
        "notice": "高风险 RAM 写入。公开 kit 只支持 FX30 6.01；拔电池 10 秒恢复。执行前相机设为 XAVC S 4K 24p/25p，保持开机。",
        "script": "fx30_open_gate.py", "args": ["apply", "--yes"],
    },
    {
        "num": 29, "group": "OG 功能", "subgroup": None,
        "command": "OG: putback",
        "description": "撤销 open gate RAM 补丁。",
        "notice": "写入 RAM 回滚值。执行过程中相机保持开机；拔电池 10 秒也可恢复 stock。",
        "script": "fx30_open_gate.py", "args": ["putback", "--yes"],
    },
]

FEATURE_BY_ID = {str(item["num"]): item for item in FEATURE_ITEMS}


PILOT_ITEMS = [
    {
        "num": 1,
        "command": "PILOT: plan",
        "description": "查看 SD 卡部署流程和验证边界。",
        "notice": "只显示流程，不连接相机，不写 SD 卡或固件。",
        "args": ["plan"],
    },
    {
        "num": 2,
        "command": "PILOT: doctor",
        "description": "检查本地 Pilot 工具和 FX30 参考映射。",
        "notice": "只检查本地文件，不连接相机。",
        "args": ["doctor"],
    },
    {
        "num": 3,
        "command": "PILOT: sd-list",
        "description": "读取 SD 卡 /pilot/modules.json 模块列表。",
        "notice": "只读取 SD 卡，不修改 SD 卡或相机。SD 卡建议使用 exFAT。",
        "args": ["sd-list"],
        "card": True,
    },
    {
        "num": 4,
        "command": "PILOT: sd-deploy",
        "description": "校验并部署指定的兼容 Pilot 模块。",
        "notice": "写入所选 SD 卡的 /pilot 目录并更新 modules.json；备份已有同名模块及清单。不安装 Pilot 框架。",
        "args": ["sd-deploy"],
        "card": True,
    },
    {
        "num": 5,
        "command": "PILOT: sd-logs",
        "description": "导出 SD 卡上的 Pilot 日志。",
        "notice": "只读取 SD 卡日志并保存到本地 pilot/local。",
        "args": ["sd-logs"],
        "card": True,
    },
    {
        "num": 6,
        "command": "PILOT: fw-check",
        "description": "核对本地 appFw.so 的大小与 SHA-256。",
        "notice": "只读本地文件。参考映射版本标为 unknown，哈希命中不代表真机兼容。",
        "args": ["fw-check"],
    },
    {
        "num": 7,
        "command": "PILOT: still-read",
        "description": "从 FX30 PDT 快照读取 RAW 压缩与连拍模式。",
        "notice": "只读取本地 FX30 快照。识别到设置值不代表已经验证出片或连拍速度。",
        "args": ["still-read"],
    },
]

PILOT_BY_ID = {str(item["num"]): item for item in PILOT_ITEMS}


def prompt_path(prompt):
    return input(prompt).strip().strip('"')


def prompt_card_root():
    answer = prompt_path("输入 SD 卡根路径（例如 F:\\，留空取消）: ")
    if len(answer) == 2 and answer[1] == ":":
        answer += "\\"
    return answer


def execute_pilot(choice):
    item = PILOT_BY_ID.get(choice)
    if item is None:
        print("无效选择。")
        input("按回车继续。")
        return

    args = list(item["args"])
    notice = item["notice"]
    if item.get("card"):
        card = prompt_card_root()
        if not card:
            return
        args.extend(["--card", card])
        notice += f"\n目标 SD 卡：{card}"
    if args[0] == "sd-deploy":
        module = prompt_path("输入兼容的 Pilot .so 路径（留空取消）: ")
        if not module:
            return
        digest = input("输入来自可信来源的模块 SHA-256: ").strip()
        args.extend([module, "--sha256", digest])
        if core.run_pilot([*args, "--dry-run"]) != 0:
            input("\n按回车返回。")
            return
        notice += f"\n模块：{module}\nSHA-256：{digest}"
        args.append("--yes")
    elif args[0] == "fw-check":
        image = prompt_path("输入本地 appFw.so 路径（留空取消）: ")
        if not image:
            return
        args.append(image)
    elif args[0] == "still-read":
        snapshot = prompt_path("输入本地 FX30 PDT 快照路径（留空取消）: ")
        if not snapshot:
            return
        args.append(snapshot)

    action = f'{item["command"]} --- {item["description"]}'
    if confirm_execution(action, notice):
        core.run_pilot(args)
        input("\n按回车返回。")


def pilot_menu():
    while True:
        clear_screen()
        print("=" * 64)
        print("Pilot SD 卡 / 离线固件检查")
        print("=" * 64)
        print("SD 部署需要相机已安装兼容的 Pilot 框架。不连接 USB，不写固件。")
        print("-" * 64)
        for item in PILOT_ITEMS:
            print_feature_row(item["num"], item["command"], item["description"])
        print("  0. 返回")

        choice = input("输入数字: ").strip()
        if choice == "0":
            return
        execute_pilot(choice)


def execute(choice):
    if choice == "2":
        snapshot = core.choose_snapshot()
        if snapshot is None:
            input("按回车返回。")
            return
        item = FEATURE_BY_ID[choice]
        action = f'{item["command"]} --- {item["description"]}'
        notice = f"写入完整快照：{snapshot}。执行前会保存当前状态。"
        if confirm_execution(action, notice):
            core.run_tool(item["script"], ["restore", str(snapshot), "--yes"])
            input("\n按回车返回。")
        return

    item = FEATURE_BY_ID.get(choice)
    if item is None:
        print("无效选择。")
        input("按回车继续。")
        return
    action = f'{item["command"]} --- {item["description"]}'
    if confirm_execution(action, item["notice"]):
        if choice == "20":
            source = input("输入原始 appFw.so 路径: ").strip()
            output = input("输入补丁版输出路径: ").strip()
            if source and output:
                core.run_tool(item["script"], ["patch", source, output, "--force"])
        else:
            core.run_tool(item["script"], item["args"])
        input("\n按回车返回。")


def print_feature_row(number, command, description):
    print(f" {number:2d}. {command:<36} --- {description}")


def feature_menu():
    while True:
        clear_screen()
        print("=" * 64)
        print("功能解锁")
        print("=" * 64)

        current_group = None
        current_subgroup = None
        for item in FEATURE_ITEMS:
            if item["group"] != current_group:
                if current_group is not None:
                    print("-" * 64)
                print(item["group"])
                if item["group"] == "固件注入":
                    print("提醒：谨慎使用。写入前会自动保存快照；实验模式每次只测一个。")
                if item["group"] == "OG 功能":
                    print("提醒：RAM 补丁会写相机内存；拔电池 10 秒恢复；只在支持版本执行。")
                current_group = item["group"]
                current_subgroup = None
            if item["subgroup"] != current_subgroup:
                if item["subgroup"] is not None:
                    print(item["subgroup"])
                current_subgroup = item["subgroup"]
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
        print("FX30")
        print("=" * 64)
        print("  1. 下载 Zadig")
        print("  2. 检查环境")
        print("  3. 功能解锁")
        print("  4. 卸载 libusbK")
        print("  5. Pilot SD 卡与离线检查")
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
        elif choice == "5":
            pilot_menu()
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
