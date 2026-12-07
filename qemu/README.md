# qemu/ · FX30 QEMU 模拟器区

在 WSL2 里运行索尼 ILME-FX30 6.01 官方固件的增强套件。
上游基础：[chocotan/fx30-qemu](https://github.com/chocotan/fx30-qemu)（MIT）。

**完整部署指南 → [`docs/10-qemu-wsl2-deployment.md`](../docs/10-qemu-wsl2-deployment.md)**
**agent 复现指南 → [`AGENTS.md`](../AGENTS.md)**

## 被 git 跟踪的内容

```text
qemu/
  README.md           本文件
  fx30-start.bat      Windows 一键启动（调 WSL 里的 fx30-start.sh）
  kit/                ★ 增强套件 —— 拷贝进 fx30-qemu 克隆的 overlay + 交互工具
    install.sh        一键安装（用法: bash install.sh /root/fx30/fx30-qemu）
    navdriver.py      交互导航器: 队列式按键 + bootseq 宏 + PROBE 探针
    keypad.py         终端键盘映射
    fx30-start.sh     WSL 一键启动脚本
    ppm2png.py        纯 Python PPM→PNG
    overlay/
      tools/patch-appfw-rawmenu.py   RAW 文件类型菜单补丁器（5字节等长）
      tools/stage-ui.py              打包器 +FX30_RAW_MENU +连拍/RAW链式组合
      tools/run-ui.py                验收器 +--raw-menu/--display
      runtime/analysis/fx30_qemu.py  速度优化版（loglevel=3/tb-size=1024）
```

## 被 gitignore 的本地产物（可删除再生）

```text
qemu/
  firmware/           固件资产（用户自备官方包, SHA256 33f287f3…）
  workspace/          运行克隆、构建树、截图、运行日志
  output/             验收产物
```

再生成前提：①`firmware/BODYDATA-6.01.DAT` 还在；②上游仓库仍可克隆。
固件二进制是索尼版权物，**永远不会**进入本仓库。
