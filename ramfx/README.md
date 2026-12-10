# FX30 RAMFX

RAMFX 是独立的 FX30 6.01 QEMU 纯 RAM 实验：借鉴 Wildcard 的运行时菜单/功能切换思路，不依赖外部模块框架或固件补丁。共享 `qemu/kit` 的按键和帧工具。

它不是真机部署方案，不写固件、PDT/BK4 或 SD 配置。

## 运行

新开 QEMU 实验前按仓库约定先完整重启 WSL。进入 Ubuntu，以 root 在仓库根目录运行：

```bash
bash ramfx/start.sh --prepare-only       # 只打包，不启动
bash ramfx/start.sh                      # 旧的终端 RAW 门控实验
bash ramfx/start.sh --stock-control      # 原厂对照，不加载 RAMFX
bash ramfx/start.sh --entry-preview --no-thread-probe  # 只验证入口可见
bash ramfx/start.sh --native-menu --no-thread-probe    # 验证只读原生子菜单
```

已有 QEMU 正在运行时，启动模式会拒绝执行。测试 initrd 使用经 SHA-256 校验的原厂 `appFw.so` 和 CP 镜像；不会修改已有测试卡、guest root 或 `ui.cpio`。

## 模式边界

- `--entry-preview` 只发布 `44/56 操作カスタマイズ` 中的 RAMFX 行，不注册子菜单；不要在该行按 Enter。
- `--native-menu` 注册 `RAMFX → Status - read only` 只读子菜单，用于验证进入、返回和重进。
- 默认模式是旧的终端 RAW 门控实验，不新增机内菜单行。`wildcard-menu.py` 只在该模式使用。
- 原生菜单和 RAW 后端仍未达到真机功能验收标准；QEMU 中菜单可见或内存写入成功都不等于真机出片/录制验证。

## 验收资料

- [菜单移植笔记](menu-investigation.md)：FX30/a6700 菜单结构差异和已排除路径。
- [测试方案](test-plan.md)：对照、复验和放行标准。
- [执行方案](execution-plan.md)：纯 RAM 菜单的分阶段实施顺序。

## 色彩状态

`python3 ramfx/fx30_lmat.py /path/to/cpapp-b.bin` 只读检查 FX30 Lmat / Chroma 注册表。已知 Lmat 表区 `0x013298c8`、长度 `0x7000`，但 Creative Look 活动槽及刷新时机仍未确认。当前 guest 不写 CP。

主机侧测试：

```bash
gcc -std=c11 -Wall -Wextra -Werror '-DFX30_LOOK_PROFILE="test-look-profile.h"' \
    ramfx/test-ramfx.c -o /tmp/fx30-test-ramfx
/tmp/fx30-test-ramfx
```
