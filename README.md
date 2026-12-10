# fx30-fw-search

索尼 ILME-FX30 6.00/6.01 固件逆向与功能验证工具链，覆盖：

- PDT/BK4 设置注入：无损压缩 RAW、隐藏连拍
- RAM-only 补丁：Open Gate
- QEMU 全系统模拟：官方固件启动、菜单导航、appFw 补丁验证
- RAMFX：纯 RAM 菜单与功能切换研究

仓库只保存文档、脚本和参考项目索引。索尼固件、PDT/BK4 快照、机身唯一数据、解密后的完整分区和可直接刷入的修改固件不入库。

## 能力状态

| 功能 | 修改方式 | 验证状态 | 回滚 |
|---|---|---|---|
| 无损压缩 RAW | PDT 单字节 `0x913a2: 05 → 01` | 真机已验证出片 | `write-compressed` 或完整快照 |
| 无压缩 RAW | PDT 单字节 `0x913a2 → 00` | 实验项，实机待验证 | `write-compressed` 或完整快照 |
| 隐藏连拍 | PDT `0x8EF80` / `0x91690` 成对写入 | `burst` / `single` 有实机验证记录 | `single` 或完整快照 |
| Open Gate | RAM patch | 公开 kit 支持 FX30 6.01 4K | 拔电池 10 秒 |
| RAW 菜单显隐 | appFw 15 字节等长补丁 | QEMU 菜单和选中链已验证 | 回刷原件；真机需清 WBI |
| QEMU 模拟 | 不改相机 | FX30 6.01 官方固件可启动到原厂菜单 | 不涉及真机 |
| RAMFX | QEMU 内纯 RAM 实验 | 研究阶段 | 重启进程恢复 |

注意：RAW 无损压缩的 PDT 注入不依赖 RAW 菜单补丁。菜单补丁用于显示和验证菜单链，属于固件补丁路线；PDT 路线只写设置区。

## 主要路径

```text
fx30.py             # RAM-only / 可逆操作入口
fx30_flash.py       # PDT、固件补丁等持久化修改入口
tools/              # USB、PDT、Open Gate、补丁和检查工具
qemu/               # QEMU 启动脚本与增强套件
ramfx/              # 纯 RAM 菜单和功能实验
docs/               # 使用指南与稳定研究结论
reference/          # 上游参考项目 submodule
dumps/              # 本地快照，不入库
```

## 快速开始

```bash
git clone --recurse-submodules git@github.com:fantangCK/fx30-fw-search.git
cd fx30-fw-search
python fx30.py
```

首次运行会创建 `.venv`、安装依赖并初始化 PMCA submodule。也可以只初始化环境：

```bash
python tools/fx30_tool.py --setup-only
python tools/fx30_tool.py --env
```

两个交互入口分开使用：

```bash
python fx30.py          # 环境检查、Open Gate 等 RAM-only / 可逆操作
python fx30_flash.py    # PDT 写入、快照恢复、离线固件补丁等持久化操作
```

`fx30_flash.py` 中的写入不会因为拔电池恢复。执行前保留 `dumps/` 下自动保存的完整快照。

## Windows USB 驱动

Windows 侧需要用 Zadig 把两个相机 USB 设备绑定到 libusbK：

1. 相机 USB 模式设为“海量存储器”。
2. 运行 `python fx30.py`，选择“下载 Zadig”。
3. 在 Zadig 中启用 `Options → List All Devices`。
4. 给 `054C:0E0E` 安装 libusbK。
5. 给 `054C:0336` 安装 libusbK。
6. 重新运行环境检查。

## 常用命令

以下命令假设已经初始化并激活 `.venv`。

### RAW 压缩类型

```bash
python tools/pdt_lossless_raw.py probe
python tools/pdt_lossless_raw.py write-lossless --dry-run
python tools/pdt_lossless_raw.py write-lossless --yes
python tools/pdt_lossless_raw.py write-compressed --yes
```

`write-lossless` 写入 `0x913a2 = 01`。写入后需要冷启动：拔 USB、取电池、等待至少 30 秒、装回电池再开机。随后拍摄一张 RAW，并用 ARW 解析工具确认实际编码。

### 隐藏连拍

```bash
python tools/fx30_burst_write.py probe
python tools/fx30_burst_write.py burst --dry-run
python tools/fx30_burst_write.py burst --yes
python tools/fx30_burst_write.py single --yes
```

`burst` 和 `single` 会同时写入 `0x8EF80` 与 `0x91690`。其他 preset 属于实验项，需要显式加 `--experimental`，每次只测试一个。

### Open Gate

```bash
python tools/fx30_tool.py og plan
python tools/fx30_tool.py og apply --dry-run
python tools/fx30_tool.py og check --firmware 6.01
```

Open Gate 是 RAM patch，不写固件，不写 PDT。公开 kit 只开放 FX30 6.01 的 4K Open Gate；执行前按 `og plan` 检查相机状态。

### PDT 检查和快照

```bash
python tools/pdt_inspect.py probe
python tools/pdt_inspect.py check dumps/example.bin --features
python tools/pdt_inspect.py compare before.bin after.bin --gap 2
```

完整快照恢复优先于手写字节回滚：

```bash
python tools/pdt_lossless_raw.py restore dumps/pdt_before_YYYYMMDD_HHMMSS.bin --dry-run
python tools/pdt_lossless_raw.py restore dumps/pdt_before_YYYYMMDD_HHMMSS.bin --yes
```

## QEMU 模拟

QEMU 环境可以在 WSL2 中启动 FX30 6.01 官方固件，进入原厂菜单，并通过按键注入链导航菜单。它用于验证菜单结构、运行时状态和补丁行为，不能验证真实传感器出片。

部署和故障排除见：

- [QEMU 部署与操作](docs/qemu.md)
- [RAW 菜单补丁](docs/raw-menu-patch.md)

固件文件需要自行从合法的索尼官方更新包提取，仓库不提供。

## 文档

- [PDT 注入与快照恢复](docs/pdt.md)
- [Open Gate](docs/open-gate.md)
- [QEMU 部署与操作](docs/qemu.md)
- [RAW 菜单补丁](docs/raw-menu-patch.md)
- [RAMFX 实验](ramfx/README.md)

## 参考项目

`reference/` 中的 submodule 只用于溯源和对照，不直接修改：

- `reference/fx30-senser-map`：FX30 服务通道、PDT、连拍和 Open Gate 实测资料
- `reference/fx30_fw`：FX30 6.01 固件解包和静态功能普查
- `reference/Sony-PMCA-RE`：Senser 认证、USB 协议和 backup 结构
- `reference/fx30-open-gate-test`：Open Gate RAM patch kit
- `reference/fx30-qemu`：FX30 QEMU 上游基础
- `reference/wildcard`：a6700 RAM 菜单与功能切换参考

## 安全边界

- 只操作自己的设备。
- 写 PDT 前必须保留完整快照。
- 先 `--dry-run`，确认差异后再加 `--yes`。
- 一次只改一个变量；异常后先恢复，不连续试错。
- 禁止使用 `0x4003 FORMAT` 和 `0x4006 FIRMUP`。
- 固件补丁与 PDT 注入是两条路线；真机刷入补丁前必须清理 WBI。
- QEMU 菜单验证不等于真机出片验证。
