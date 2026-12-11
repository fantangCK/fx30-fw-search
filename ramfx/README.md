# FX30 RAMFX

RAMFX 是独立的 FX30 6.01 QEMU 运行时菜单实验：借鉴 Wildcard 的原生菜单思路，不依赖外部模块框架或固件补丁。菜单安装和 hook 只存在于进程内存；RAW/Burst 功能项调用原厂 setter，因此设置本身按原厂路径处理，不能简单等同为“拔电即恢复”。

它不是真机部署方案，不直接写固件、PDT/BK4 或 SD 配置。

## 运行

新开 QEMU 实验前按仓库约定先完整重启 WSL。进入 Ubuntu，以 root 在仓库根目录运行：

```bash
bash ramfx/start.sh --prepare-only       # 只打包，不启动
bash ramfx/start.sh                      # 旧的终端 RAW 门控实验
bash ramfx/start.sh --stock-control      # 原厂对照，不加载 RAMFX
bash ramfx/start.sh --entry-preview  # 只验证入口可见
bash ramfx/start.sh --native-menu    # 测试 RAMFX 原生菜单
```

已有 QEMU 正在运行时，启动模式会拒绝执行。测试 initrd 使用经 SHA-256 校验的原厂 `appFw.so` 和 CP 镜像；不会修改已有测试卡、guest root 或 `ui.cpio`。guest `/proc` 线程扫描默认关闭；只有明确诊断需要时才加 `--thread-probe`（旧拼写 `--no-thread-probe` 仍接受但已是默认行为）。

## 原生菜单行为

- `--entry-preview` 只发布 `44/56 操作カスタマイズ` 中的 RAMFX 行，不注册子菜单；不要在该行按 Enter。
- `--native-menu` 注册 `RAMFX` 子菜单（两级 pseudo-三级：分类页→行页）。上下键选择，ENTER 调用原厂 setter；读回成功后返回父页。MENU 或 LEFT 逐级返回（叶级→分类页，分类页→关列表），不写设置。`*` 表示当前值。产物名 `ramfx.so`。
- RAW 提供 `Lossless`、`Compressed`、`Uncompressed`；只改主槽 `0x387`，不切换 File Format，双槽上下文不写。
- Burst 提供 `Hi+`、`Hi`、`Mid`、`Lo` 和 `Drive: Single`；只在静态照片模式提交，Drive 仅在 Single/Continuous 间切换。
- 原厂 setter 可以按正常路径持久化。测试后应把 RAW/Burst 改回进入前的值；进程重启只能移除 RAMFX 菜单和 hook，不能作为设置回滚手段。

## 当前验证状态

QEMU 已验证：

- RAMFX 入口、子页、返回和重进。
- RAW getter/setter 读回链：`5 → 1 → 0 → 5`。
- Burst 部分档位读回链：Hi+ `0/0 → 1/0`、Hi `1/0 → 1/1`，以及一轮 `0/0 → 1/3 → 0/3`。
- `IMLOG` 串口提取链和按键两边沿回执。

未验证或未通过：

- Mid 档位在一次提交前遇到已知 QEMU 基线 `mm/slab.c:2984`，不能计为通过。
- QEMU 无 CMOS，不能验证 ARW 编码、位深、连拍帧率、缓冲或写卡影响。
- `0x1100` 是否由后续通知/规则引擎联动仍未动态确认。
- 真机兼容性、跨重启持久化和恢复流程未验收。

关键证据在 `ramfx/evidence/`，静态 setter 分析见 [R3 原厂 setter 证据](evidence/r3-static-setters.md)。

## IMLOG 采集

`navdriver.py` 支持 `IMLOG` 队列命令，用于经串口读取 guest `/tmp/im.log` 中的 `FX30_RAMFX` 行。等待 `NAVLOOP_START` 并在帧中确认 RAMFX 高亮后，对同一个 run 显式执行：

```bash
bash ramfx/menu-back-probe.sh "$RUN"
bash ramfx/menu-back-collect.sh "$RUN"
```

脚本不向异常监视器发送 shell 命令。`PROBE_DONE` 只表示采集完成，不代表菜单行为已经验收。

## 技术文档

- [菜单移植笔记](menu-investigation.md)：FX30 菜单结构、键路由、setter 和当前边界。
- [验收方案](test-plan.md)：对照、复验和放行标准。

## 色彩状态

`python3 ramfx/fx30_lmat.py /path/to/cpapp-b.bin` 只读检查 FX30 Lmat / Chroma 注册表。已知 Lmat 表区 `0x013298c8`、长度 `0x7000`，但 Creative Look 活动槽及刷新时机仍未确认。当前 guest 不写 CP。

主机侧测试：

```bash
gcc -std=c11 -Wall -Wextra -Werror '-DFX30_LOOK_PROFILE="test-look-profile.h"' \
    ramfx/test-ramfx.c -o /tmp/fx30-test-ramfx
/tmp/fx30-test-ramfx
```
