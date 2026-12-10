# FX30 Wildcard / RAMFX

独立的 FX30 6.01 QEMU 实验。借鉴 Wildcard 的 RAM 功能切换与回滚，以及 Pilot 的菜单研究证据，但不链接、不加载任何 Pilot 模块，不需要 Pilot 固件补丁。共享 `qemu/kit` 的普通模拟器按键和帧工具。

## 运行

新开 QEMU 实验前按仓库约定先完整重启 WSL。进入 Ubuntu，以 root 在仓库根目录运行：

```bash
bash ramfx/start.sh --prepare-only  # 只打包，不启动
bash ramfx/start.sh               # 打包并启动一个独立的 QEMU 实例
bash ramfx/start.sh --stock-control  # 同一 QEMU 环境，不加载 Wildcard 或 Pilot
```

测试 initrd 使用 SHA-256 校验过的原厂 `appFw.so` 和 CP 镜像；不会修改已有测试卡、guest root 或 `ui.cpio`。已有 QEMU 正在运行时，启动模式会拒绝执行。

第二个终端用启动脚本打印的 `wildcard-menu.py` 命令查看状态或切换 RAW 门控。也可用普通 `keypad.py` 进入原生 RAW 菜单检查；当前没有独立的机内 Wildcard 菜单。RAW 开关控制三个菜单组的显隐，不修改 RAW 压缩设置或 PDT。

**验收时不要在 `44/56 操作カスタマイズ` 找 Wildcard。** 当前启动序列停在这一页，但这里不会新增一行。先在终端控制菜单选 `2 RAW unlock`，看到 `RAW verified` 后退出并重新打开相机菜单，在静态照片模式进入 `撮影 → 画質/記録 → 画質/画像サイズ設定`，把文件格式设为 `RAW`，检查 `RAW記録方式` 是否出现，以及能否看到 `非圧縮 / ロスレス圧縮 / 圧縮`。终端菜单选 `3 RAW stock` 可恢复门控。原生菜单路径参考 [RAW v2 验证记录](../docs/12-rawmenu-v2-success.md)；那次用的是启动前补丁，不等同于本版的运行中切换验证。

2026-12-10，QEMU 实例 `ramfx-20261210-002805-XSuU`：独立模块报 `FX30_WILDCARD_READY`，四键启动序列均被消费。终端菜单实测 `Stock → Three RAW types → Stock`，两次切换均收到 guest 的 `RAW verified`。这验证了 RAM 字节写入与恢复，尚未目视确认原生菜单刷新或三选项可选。

原生菜单移植调研和画质页卡死证据见 [菜单移植笔记](menu-investigation.md)。
分阶段对照、复验和放行标准见 [测试方案](test-plan.md)。

## 色彩状态

`python3 ramfx/fx30_lmat.py /path/to/cpapp-b.bin` 只读检查 FX30 Lmat / Chroma 注册表。已知 Lmat 表区 `0x013298c8`、长度 `0x7000`，但尚未确认 Creative Look 活动槽及刷新时机。Soft Color / Muted Color 的 Q10 矩阵运算仅用于主机测试；当前 guest 不写 CP，即使曾经运行过 Pilot。

```bash
gcc -std=c11 -Wall -Wextra -Werror '-DFX30_LOOK_PROFILE="test-look-profile.h"' \
    ramfx/test-ramfx.c -o /tmp/fx30-test-ramfx
/tmp/fx30-test-ramfx
```
