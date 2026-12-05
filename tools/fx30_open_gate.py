#!/usr/bin/env python3
"""FX30 open-gate RAM patch launcher.

Wraps ArcaneLantern/fx30-open-gate-test. The public kit supports the
4K open-gate state on FX30 6.01. The FX30 6.00 recipe documented in
fx30-senser-map requires custom N102/N97 payload libraries that are not
part of that public kit, so this wrapper does not fabricate them.
"""

import argparse
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
KIT_ROOT = REPO_ROOT / "reference" / "fx30-open-gate-test"
KIT_WINDOWS = KIT_ROOT / "windows"
RUNNER = KIT_WINDOWS / "tools" / "camera_tests" / "CT6_memory_read_check" / "fx30_run.py"
APPLY = KIT_WINDOWS / "tools" / "camera_tests" / "CT6_memory_read_check" / "fx30_apply.py"
PUBLIC_FIRMWARE = "6.01"


def print_step(message):
    print(f"[STEP] {message}", flush=True)


def print_warn(message):
    print(f"[WARN] {message}", flush=True)


def print_ok(message):
    print(f"[OK] {message}", flush=True)


def ensure_kit():
    if not (REPO_ROOT / ".git").exists():
        if APPLY.is_file() and RUNNER.is_file():
            return
        raise RuntimeError("open-gate kit 缺失，且当前目录不是 git clone。")

    print_step("更新 reference/fx30-open-gate-test 到上游最新版")
    result = subprocess.run(
        ["git", "submodule", "update", "--init", "--remote", "reference/fx30-open-gate-test"],
        cwd=REPO_ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if result.returncode != 0:
        if APPLY.is_file() and RUNNER.is_file():
            print_warn("上游更新失败，使用当前本地 reference 副本。")
        else:
            raise RuntimeError("reference/fx30-open-gate-test 初始化或更新失败。")
    if not APPLY.is_file() or not RUNNER.is_file():
        raise RuntimeError("reference/fx30-open-gate-test 内容不完整。")

    rev = subprocess.run(
        ["git", "-C", str(KIT_ROOT), "rev-parse", "--short", "HEAD"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    if rev.returncode == 0:
        print_ok(f"open-gate reference: {rev.stdout.strip()}")


def run_public(script, args):
    ensure_kit()
    cmd = [sys.executable, "-I", "-B", str(script), *args]
    print_step("运行: " + " ".join(cmd))
    return subprocess.run(cmd, cwd=KIT_WINDOWS).returncode


def command_plan(_args):
    print("FX30 open gate 功能边界")
    print("-" * 64)
    print("实现方式：RAM patch，不写固件，不写 PDT。拔电池 10 秒恢复 stock。")
    print("上游实现：ArcaneLantern/fx30-open-gate-test。")
    print("适配记录：t2r05/fx30-senser-map。")
    print()
    print("本工具当前开放的实机入口：")
    print("  FX30 6.01：公开 kit 的 4K open gate（3840x2560）apply / putback。")
    print("  首次只建议 XAVC S 4K 24p/25p；先录 XAVC S，再考虑 XAVC HS。")
    print()
    print("未开放的 6.00 路线：")
    print("  fx30-senser-map 已验证 N102 -> L5 -> L16 -> N97。")
    print("  但 N102/N97 是本地 relink 产物，不在公开 kit 中；本工具不会伪造 payload。")
    print()
    print("未开放的 6.01 50p 路线：")
    print("  fx30-senser-map 使用 L5 + L16 + N100 + S16 验证过 HS 4:2:0 10-bit 50p。")
    print("  N100 同样是定制 payload，不在公开 kit 中。")
    print()
    print("公开 kit 的 5.7K 状态仍标注为 NOT RUN ON ANY FX30；本工具只允许 dry-run/selftest 查看。")
    return 0


def command_check(args):
    return run_public(RUNNER, [args.step, "--go", "--firmware-shown", args.firmware])


def command_apply(args):
    if not args.dry_run:
        print_warn("该操作会写相机运行内存。拔电池 10 秒恢复；执行过程中相机保持开机。")
        print_warn("公开 kit 只开放 FX30 6.01。6.00 的 N102/N97 payload 不在当前仓库。")
        firmware = input("Firmware version in the camera's menu: ").strip()
        if firmware != PUBLIC_FIRMWARE:
            print_warn(f"当前只开放 {PUBLIC_FIRMWARE} 的公开 kit。输入 {firmware}，未执行。")
            return 2
        if not args.yes:
            raise RuntimeError("RAM patch 需要显式添加 --yes。先使用 --dry-run 检查。")
    extra = []
    if args.no_screen:
        extra.append("--no-screen")
    if args.no_meta:
        extra.append("--no-meta")
    if args.movie_check:
        extra.append("--movie-check")
    if args.variant_b:
        extra.append("--variant-b")
    if args.k57:
        extra.append("--57")
    if args.ddxbase:
        extra.append("--ddxbase")
    if args.dry_run:
        extra.append("--dry-run")
    if args.selftest:
        extra.append("--selftest")

    ensure_kit()
    cmd = [sys.executable, "-I", "-B", str(APPLY), args.action, *extra]
    print_step("运行: " + " ".join(cmd))
    if args.dry_run or args.selftest:
        return subprocess.run(cmd, cwd=KIT_WINDOWS).returncode
    child_input = f"{PUBLIC_FIRMWARE}\nYES\n"
    return subprocess.run(cmd, cwd=KIT_WINDOWS, input=child_input, text=True).returncode


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("plan", help="show supported recipes and boundaries")
    p.set_defaults(func=command_plan)

    for name in ("check", "dump"):
        p = sub.add_parser(name, help=f"run the public kit's read-only {name}")
        p.add_argument("--firmware", default=PUBLIC_FIRMWARE)
        p.set_defaults(func=command_check, step=name)

    for name in ("apply", "putback"):
        p = sub.add_parser(name, help=f"{name} the public kit's RAM patch")
        p.add_argument("--yes", action="store_true", help="confirm camera memory write")
        p.add_argument("--dry-run", action="store_true", help="simulate without sending to camera")
        p.add_argument("--selftest", action="store_true", help="run the kit's simulated self-tests")
        p.add_argument("--no-screen", action="store_true", help="omit the rear-screen step")
        p.add_argument("--no-meta", action="store_true", help="keep MP4 headers at 3840x2160")
        p.add_argument("--movie-check", action="store_true", help="run the optional read-only movie-mode check")
        p.add_argument("--variant-b", action="store_true", help="use the experimental sensor variant B")
        p.add_argument("--57", dest="k57", action="store_true", help="show the untested 5.7K state; dry-run/selftest only in this wrapper")
        p.add_argument("--ddxbase", action="store_true", help="include the offline-emulated dead/hot-pixel fix")
        p.set_defaults(func=command_apply, action=name)

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if getattr(args, "k57", False) and not (args.dry_run or args.selftest):
        raise RuntimeError("5.7K 状态未在任何 FX30 上跑过。当前只允许 --dry-run 或 --selftest。")
    if getattr(args, "ddxbase", False) and not (args.dry_run or args.selftest):
        raise RuntimeError("ddxbase 只做离线仿真验证。当前只允许 --dry-run 或 --selftest。")
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print_warn("Interrupted")
        return 130
    except Exception as exc:
        print(f"[FAIL] {exc}", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
