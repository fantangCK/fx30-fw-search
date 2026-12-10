#!/usr/bin/env python3
"""Interactive FX30 PDT experiment launcher.

The script bootstraps a repo-local virtualenv, installs the small dependency
set, ensures the Sony-PMCA-RE submodule is present, and then dispatches to the
single-purpose tools in this directory.
"""

import os
import subprocess
import sys
import venv
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
VENV_DIR = REPO_ROOT / ".venv"
REQUIREMENTS = REPO_ROOT / "requirements.txt"
PMCA_MARKER = REPO_ROOT / "reference" / "Sony-PMCA-RE" / "pmca" / "usb" / "sony.py"


def print_step(message):
    print(f"[STEP] {message}", flush=True)


def print_ok(message):
    print(f"[OK] {message}", flush=True)


def print_fail(message):
    print(f"[FAIL] {message}", flush=True)


def venv_python():
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def in_target_venv():
    try:
        return Path(sys.prefix).resolve() == VENV_DIR.resolve()
    except Exception:
        return False


def run(cmd, cwd=REPO_ROOT):
    print_step("运行: " + " ".join(str(x) for x in cmd))
    return subprocess.run([str(x) for x in cmd], cwd=cwd).returncode


def dependencies_ready(python):
    code = "import usb; import Cryptodome.Hash.SHA256"
    result = subprocess.run(
        [str(python), "-c", code],
        cwd=REPO_ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def libusb_backend_ready(python):
    code = "import usb.core; usb.core.find()"
    result = subprocess.run(
        [str(python), "-c", code],
        cwd=REPO_ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def bootstrap_venv():
    python = venv_python()
    if not python.is_file():
        print_step(f"创建虚拟环境: {VENV_DIR}")
        venv.EnvBuilder(with_pip=True, clear=False, symlinks=(os.name != "nt")).create(VENV_DIR)

    if not dependencies_ready(python):
        print_step("安装 Python 依赖到 .venv")
        rc = run([python, "-m", "pip", "install", "--disable-pip-version-check", "-r", REQUIREMENTS])
        if rc != 0:
            raise RuntimeError("依赖安装失败。检查网络或 pip 源后重试。")

    if not dependencies_ready(python):
        raise RuntimeError("依赖安装后仍无法导入 pyusb / pycryptodomex。")

    if not libusb_backend_ready(python):
        print_step("libusb backend 不可用，尝试安装 libusb-package")
        rc = run([python, "-m", "pip", "install", "--disable-pip-version-check", "libusb-package"])
        if rc != 0:
            raise RuntimeError("libusb-package 安装失败。Windows 还需要用 Zadig 配置 libusbK。")

    if not libusb_backend_ready(python):
        raise RuntimeError("libusb backend 仍不可用。Windows 还需要用 Zadig 配置 libusbK。")
    return python


def reexec_in_venv(entry=None):
    if in_target_venv():
        return
    python = bootstrap_venv()
    target = Path(entry).resolve() if entry is not None else Path(__file__).resolve()
    print_step("切换到 .venv Python")
    result = subprocess.run([str(python), str(target), *sys.argv[1:]], cwd=REPO_ROOT)
    raise SystemExit(result.returncode)


def prepare(entry=None):
    reexec_in_venv(entry)
    ensure_pmca()


def ensure_pmca():
    if PMCA_MARKER.is_file():
        print_ok("PMCA submodule 可用")
        return

    print_step("PMCA submodule 缺失，尝试初始化")
    if not (REPO_ROOT / ".git").exists():
        raise RuntimeError(
            "当前目录不是 git clone。无法自动初始化 submodule。请使用 git clone --recurse-submodules。"
        )
    rc = run([
        "git",
        "submodule",
        "update",
        "--init",
        "--recursive",
        "reference/Sony-PMCA-RE",
    ])
    if rc != 0 or not PMCA_MARKER.is_file():
        raise RuntimeError("PMCA submodule 初始化失败。")
    print_ok("PMCA submodule 初始化完成")


def tool_python_file(name):
    return TOOLS_DIR / name


def run_tool(script, args):
    return run([sys.executable, tool_python_file(script), *args])


def run_pilot(args):
    return run([sys.executable, REPO_ROOT / "pilot" / "fx30_pilot.py", *args])


def confirm_write(action):
    print(f"\n即将执行：{action}")
    print("该操作只写 PDT 设置区，不写固件分区。写入前脚本会自动保存完整快照。")
    answer = input("输入 YES 继续，其他输入取消: ").strip()
    if answer != "YES":
        print("已取消。")
        return False
    return True


def choose_snapshot():
    dump_dir = REPO_ROOT / "dumps"
    files = sorted(dump_dir.glob("*.bin"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        print_fail("dumps/ 下没有快照。")
        return None

    print("\n可用快照（最新在前）：")
    shown = files[:12]
    for i, path in enumerate(shown, 1):
        print(f"  {i}. {path}")
    print("  0. 手动输入路径")
    answer = input("选择快照编号: ").strip()
    if answer == "0":
        manual = input("输入快照路径: ").strip()
        return Path(manual).expanduser()
    try:
        index = int(answer)
        if 1 <= index <= len(shown):
            return shown[index - 1]
    except ValueError:
        pass
    print_fail("编号无效。")
    return None


def run_env_check():
    return run_tool("check_env.py", [])



def usage():
    print(
        """用法：
  python3 fx30.py                     交互菜单
  python3 tools/fx30_tool.py --setup-only 只初始化 .venv、依赖和 PMCA
  python3 tools/fx30_tool.py --env        初始化后运行环境检测
  python3 tools/fx30_tool.py raw ...      转发到 pdt_lossless_raw.py
  python3 tools/fx30_tool.py burst ...    转发到 fx30_burst_write.py
  python3 tools/fx30_tool.py inspect ...  转发到 pdt_inspect.py
  python3 tools/fx30_tool.py og ...       转发到 fx30_open_gate.py
  python3 tools/fx30_tool.py pilot ...    转发到 pilot/fx30_pilot.py

示例：
  python3 tools/fx30_tool.py raw probe
  python3 tools/fx30_tool.py raw write-lossless --dry-run
  python3 tools/fx30_tool.py burst burst --dry-run
  python3 tools/fx30_tool.py inspect probe
  python3 tools/fx30_tool.py pilot doctor
""".strip()
    )


def main():
    try:
        args = sys.argv[1:]
        if args[:1] == ["pilot"]:
            return run_pilot(args[1:] or ["--help"])

        reexec_in_venv()
        ensure_pmca()

        if not args:
            usage()
            print_fail("交互入口在仓库根目录：python3 fx30.py")
            return 2
        if args[0] in ("-h", "--help"):
            usage()
            return 0
        if args[0] == "--setup-only":
            print_ok("环境初始化完成")
            return 0
        if args[0] == "--env":
            return run_env_check()
        if args[0] == "raw":
            if len(args) == 1:
                print_fail("raw 后面需要子命令。")
                return 2
            return run_tool("pdt_lossless_raw.py", args[1:])
        if args[0] == "burst":
            if len(args) == 1:
                print_fail("burst 后面需要子命令。")
                return 2
            return run_tool("fx30_burst_write.py", args[1:])
        if args[0] == "inspect":
            if len(args) == 1:
                print_fail("inspect 后面需要子命令。")
                return 2
            return run_tool("pdt_inspect.py", args[1:])
        if args[0] == "og":
            if len(args) == 1:
                print_fail("og 后面需要子命令。")
                return 2
            return run_tool("fx30_open_gate.py", args[1:])
        print_fail(f"未知参数: {args[0]}")
        usage()
        return 2
    except KeyboardInterrupt:
        print_fail("用户中断")
        return 130
    except Exception as exc:
        print_fail(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
