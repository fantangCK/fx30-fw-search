# fx30-fw-search

索尼 ILME-FX30 6.00/6.01 固件逆向与功能验证工具链，覆盖：

- Windows/Python 主机工具：USB 环境检测、PDT/BK4 快照与设置注入
- 真机功能实验：无损压缩 RAW、隐藏连拍、Open Gate
- 离线固件分析：appFw 产品门控、菜单显隐和等长补丁生成
- WSL2/QEMU 全系统验证：官方固件启动、菜单导航、运行时状态与补丁验证
- ARW 本地解码核验：确认样片的 RAW 编码和像素量化证据
- RAMFX：FX30 6.01 下的 QEMU 原生运行时菜单实验

仓库只保存文档、脚本和参考项目索引。索尼固件、PDT/BK4 快照、机身唯一数据、解密后的完整分区和可直接刷入的修改固件不入库。

## 项目主线

仓库围绕两条互相交叉但不能混用的技术路线组织：

1. **真机设置区路线**：通过 USB/PMCA 读取或写入 PDT/BK4，
   包括无损压缩 RAW 和成对的连拍驱动枚举。
   写入前保存快照，写入后要求冷启动，并用真实 ARW 样片独立核验。
2. **模拟与运行时路线**：在 WSL2 中运行官方固件，
   验证原厂菜单、appFw 内存状态、静态产品门控和运行时 setter。
   QEMU 没有真实 CMOS，菜单或 setter 读回成功不等于真机出片成功。

此外，Open Gate 是相机运行内存中的公开 RAM patch，
RAMFX 是仅存在于 QEMU 进程内存的菜单实验；
它们都不是持久固件刷写。

## 交互入口

仓库提供两个用途明确分开的入口：

```bash
python fx30.py          # 环境检查、Open Gate 等只读/RAM-only 操作
python fx30_flash.py    # PDT 写入、快照恢复和离线固件菜单补丁
```

- `fx30.py` 不写 PDT/BK4、固件分区或持久设置。
- `fx30_flash.py` 会写持久状态；操作前脚本保存 `dumps/` 快照，
  并要求显式确认和 `--dry-run` 后的 `--yes` 实写。
- 离线固件补丁只生成本地副本，不是相机端刷写入口。

### `fx30_flash.py` 注意事项

- 该入口用于 PDT/BK4 持久设置、快照恢复和离线固件菜单补丁，**不是 RAM-only 入口**。
- 写入不会因为拔掉电池、重启或关机而自动恢复；回退必须使用完整快照或明确的恢复命令。
- 操作前确认相机使用自己的设备和合法固件版本，并保留原始 PDT/BK4 快照。
- 所有实际写入前先执行只读检查或 `--dry-run`；确认偏移、原值和目标值后再加 `--yes`。
- 每次只修改一个功能或一个 preset；写入失败、读回不一致或相机异常时停止，不连续重试。
- RAW 或连拍写入后按需要冷启动；冷启动后拍摄或进入菜单复核，不要以读回成功直接等同出片成功。
- 禁止使用 `0x4003 FORMAT` 和 `0x4006 FIRMUP`。
- 离线 appFw 补丁不会由该入口直接刷进相机；真机部署固件补丁前必须保留原件、准备恢复链路，并清理 WBI（Warm Boot Image），否则相机可能恢复旧快照。
- 未验证或推测性的连拍 preset、无压缩 RAW 和 card-speed 等实验项必须单独标记，不可作为稳定功能放行。

## 能力状态

| 功能 | 修改方式 | 验证状态 | 回滚 |
|---|---|---|---|
| 无损压缩 RAW | PDT 单字节 `0x913a2: 05 → 01` | 真机已验证出片 | `write-compressed` 或完整快照 |
| 无压缩 RAW | PDT 单字节 `0x913a2 → 00` | 实验项，实机待验证 | `write-compressed` 或完整快照 |
| 隐藏连拍 | PDT `0x8EF80` / `0x91690` 成对写入 | `burst` / `single` 有实机验证记录 | `single` 或完整快照 |
| Open Gate | RAM patch | 公开 kit 支持 FX30 6.01 4K | 拔电池 10 秒 |
| RAW 菜单显隐 | appFw 15 字节等长补丁 | QEMU 菜单和选中链已验证 | 回刷原件；真机需清 WBI |
| QEMU 模拟 | 不改相机 | FX30 6.01 官方固件可启动到原厂菜单 | 不涉及真机 |
| RAMFX | QEMU 内运行时菜单；功能项调用原厂 setter | 菜单、RAW/Burst setter 读回已在 QEMU 验证；真机未验证 | 菜单随进程消失；设置需改回或用快照恢复 |

注意：RAW 无损压缩的 PDT 注入不依赖 RAW 菜单补丁。菜单补丁用于显示和验证菜单链，属于固件补丁路线；PDT 路线只写设置区。

## 主要路径

```text
fx30.py             # RAM-only / 可逆操作入口
fx30_flash.py       # PDT、固件补丁等持久化修改入口
tools/              # USB、PDT、Open Gate、补丁、ARW 验证和检查工具
qemu/               # QEMU 启动脚本与增强套件
ramfx/              # QEMU 原生运行时菜单和 setter 实验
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

`write-lossless` 写入 `0x913a2 = 01`。写入后需要冷启动：拔 USB、取电池、等待至少 30 秒、装回电池再开机。随后拍摄一张 RAW，并用 ARW 工具确认实际编码：

```bash
python tools/arw_check.py image.ARW
python tools/arw_check.py image.ARW --quick
```

默认全量解码需要先在 Windows 上运行 `tools/arw/build_arw_verify_tools.ps1`；`--quick` 只做 Python 抽样。细节见 [ARW 验证工具](tools/arw/README.md)。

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

完整文档入口与状态术语见 [文档索引](docs/README.md)。

### 真机与离线工具

- [PDT 注入与快照恢复](docs/pdt.md)
- [Open Gate](docs/open-gate.md)
- [ARW 验证工具](tools/arw/README.md)

### QEMU 与运行时实验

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
