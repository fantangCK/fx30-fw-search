# qemu/ · FX30 QEMU 模拟器区

在 WSL2 中运行索尼 ILME-FX30 6.01 官方固件的增强套件。上游基础是 [chocotan/fx30-qemu](https://github.com/chocotan/fx30-qemu)（MIT）。

完整部署和故障排除见 [`docs/qemu.md`](../docs/qemu.md)。

## 被 git 跟踪的内容

```text
qemu/
  README.md           本文件
  fx30-start.bat      Windows 一键启动（调用 WSL 内 fx30-start.sh）
  build-qemu-wsl*.sh  QEMU 编译参考脚本
  kit/                增强套件：overlay、交互工具和安装脚本
    install.sh        安装到 fx30-qemu 克隆
    navdriver.py      队列式按键导航、bootseq 宏、帧/IMLOG 转储
    keypad.py         终端键盘映射
    fx30-start*.sh    WSL 启动脚本
    ppm2png.py        纯 Python PPM→PNG
    overlay/
      tools/patch-appfw-rawmenu.py   RAW 菜单 v2 补丁器（三槽 15 字节）
      tools/stage-ui.py              打包器，支持 RAW/连拍组合
      tools/run-ui.py                验收器
      runtime/analysis/fx30_qemu.py  速度优化版配置
```

## 被 gitignore 的本地产物

```text
qemu/
  firmware/           用户自备官方固件
  workspace/          运行克隆、构建树、截图、日志
  output/             验收产物
```

固件二进制是索尼版权物，不进入本仓库。
