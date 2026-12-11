# FX30 Pilot

Pilot 相关内容是独立子项目，根 README 不覆盖本文档。

## 当前状态

- FX30 6.01 QEMU 中已验证：框架加载、Pilot 菜单入口、子菜单、模块详情和返回导航。
- `pilot/modules/` 下是独立的运行时内存补丁模块源码：`raw`、`burst`、`cardspeed`、`opengate`（只读输出表探针）、`oversample`（HD50/59.94 手动读出，实验性）。
- `burst` 模块的 QEMU 运行时内存补丁已确认；`raw` 模块使用同一机制，其 15 字节目标与已验证的 v2 RAW 菜单补丁一致。
- 真机框架安装不在本仓库范围内。这里的 SD 卡工具只部署模块和读取日志，不安装 Pilot 框架，不写固件。

## 文档

- [SD 卡部署与离线检查](sd.md)
- [QEMU 移植要点](qemu-porting.md)
- [cardspeed 实验模块](modules/cardspeed/README.md)
- [opengate 只读探针](modules/opengate/README.md)
- [二进制存档说明](binaries/README.md)

## 工具

```bash
python pilot/fx30_pilot.py plan
python pilot/fx30_pilot.py doctor
python pilot/fx30_pilot.py sd-list --card F:/
python pilot/fx30_pilot.py sd-logs --card F:/
python pilot/fx30_pilot.py fw-check /path/to/appFw.so
python pilot/fx30_pilot.py still-read /path/to/pdt-snapshot.bin
```

也可以使用仓库根目录的 `python fx30_flash.py` 进入 Pilot SD 卡与离线检查菜单。

## 目录

```text
pilot/
  fx30_pilot.py        # 主机侧 CLI
  modules/raw/         # RAW 菜单运行时补丁模块源码
  modules/burst/       # 连拍菜单运行时补丁模块源码
  modules/cardspeed/   # 媒体速率检查绕过模块源码（实验性）
  modules/opengate/    # Open Gate 输出表只读探针
  modules/oversample/  # HD50/59.94 读出切换（实验性）
  qemu/                # QEMU 构建、补丁和启动适配
  binaries/            # 二进制存档说明；部分二进制不入库
  upstream/            # 上游 Pilot submodule
  local/               # 本地日志和 SD 备份，不入库
```

初始化上游：

```bash
git submodule update --init --recursive pilot/upstream
```
