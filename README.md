# fx30-fw-search

FX30 固件研究工程。工程围绕 FX30 6.00/6.01 的固件结构、服务通道、PDT/BK4 持久化设置、RAW type、驱动模式和菜单显隐做持续验证；当前实验主线覆盖 lossless compressed RAW、隐藏连拍、菜单显隐和 open gate。

仓库保存范围限定为文档、实验脚本和参考资料索引。固件二进制、PDT/BK4 备份、机身唯一信息和解密后的完整分区留在本地实验环境。

## QEMU 模拟验证（新主线）

**🏆 2026-12-08：无损压缩 RAW 菜单解锁 QEMU 验证成功**——15 字节等长补丁，
菜单出现 `非圧縮/ロスレス圧縮/圧縮` 且无损压缩可选中。
完整方法纪录：[docs/13-rawmenu-how-it-was-done.md](docs/13-rawmenu-how-it-was-done.md)

FX30 6.01 官方固件现在可以在 QEMU 里完整启动到原厂菜单——基于上游
[chocotan/fx30-qemu](https://github.com/chocotan/fx30-qemu)（MIT）的 WSL2 增强部署：

- 原厂启动链端到端跑通：内核 → bootin/im → appFw.so → 菜单真实渲染，WSLg 窗口直出 Windows 桌面
- 队列式按键注入 + 终端键盘映射（`qemu/kit/keypad.py`），开机宏自动重放
- RAW 文件类型菜单 5 字节补丁 + 连拍补丁链式组合打包
- 一键启动：`qemu/fx30-start.bat`（Windows）或 WSL 内 `/root/fx30-start.sh`

部署与复现：[`docs/10-qemu-wsl2-deployment.md`](docs/10-qemu-wsl2-deployment.md)（完整部署指南）、
[`AGENTS.md`](AGENTS.md)（agent 复现手册）、[`docs/09-qemu-wsl2-status.md`](docs/09-qemu-wsl2-status.md)（踩坑交接）。
增强套件在 [`qemu/kit/`](qemu/kit/)，含 install.sh 一键安装。固件二进制是索尼版权物，不入库，需自备官方包。

## 当前状态

- 无损压缩 RAW 具备继续验证价值。FX30 6.01 的应用层已经包含完整 RAW type 模型，`LOSSLESS`、`LOSSLESS_L/M/S`、`STILL_RAW_FORMAT_LLC` 都存在；PDT/BK4 里已经存在持久化 RAW type 属性，出厂值是 compressed；FX30 CP 固件也包含 LLC 控制代码，关键区域与 A6700 高度一致。
- FX30 6.00 的 PDT 写入链路已经跑通。实机日志显示 `0x913A4` 可从 `05` 写入 `01`，读回结果为 `index0=01`、`array=01050505`；写入、保存和 `StopSenser` 都返回成功。实机结论同时确认：RAW type 只改 PDT、不改菜单时无法实际使用，lossless RAW 需要菜单/应用层解锁配合。
- 隐藏连拍使用 PDT 双字段 `0x8EF80` 和 `0x91690`。`burst` 的 `01/01` 组合和 `single` 的 `00/00` 回滚组合有上游实测记录；`timer2` 有上游观察记录；`speed-priority`、`raw-burst`、`burst-self2` 属于本仓库暴露的未验证实验项。网友测试报告 FX30 6.01 的 PDT 注入开连拍依旧有效，本仓库还没有独立复测。
- 菜单显隐属于高风险固件注入研究。上游资料给出了连拍菜单相关的 7 字节 appFw 补丁证据，本仓库当前只提供离线检查和补丁构建；相机端部署、WBI 清理、原文件备份和回滚链路还没有开放。RAW 设置菜单显隐目前没有已验证补丁。
- Open gate 使用 RAM patch，不写固件，不写 PDT。公开 kit 支持 FX30 6.01 的 4K open gate；6.00 的 `N102/N97` 和 6.01 HS 50p 的 `N100` 属于 custom payload，当前仓库只记录路线，不开放写入。

## 脚本

- 我用 [`fx30.py`](fx30.py) 做根目录 Python 数字交互入口。
- [`tools/fx30_tool.py`](tools/fx30_tool.py) 负责功能整合和非交互转发，也会自动创建 `.venv`、安装依赖、初始化 PMCA。
- [`tools/pdt_lossless_raw.py`](tools/pdt_lossless_raw.py) 执行 lossless RAW 的 PDT 最小实验。
- [`tools/fx30_burst_write.py`](tools/fx30_burst_write.py) 执行隐藏连拍的双字段 PDT 实验。
- [`tools/pdt_common.py`](tools/pdt_common.py) 提供共享的 Senser 认证、HASP、版本闸门、BK4 校验和、PDT 读写和读回验证。
- [`tools/pdt_inspect.py`](tools/pdt_inspect.py) 做只读 BK4 结构检查、功能属性查看和快照差分。
- [`tools/check_env.py`](tools/check_env.py) 做一键环境检测。
- [`tools/uninstall-libusbk.ps1`](tools/uninstall-libusbk.ps1) 在 Windows 上卸载 libusbK 驱动包。
- [`tools/firmware_menu_patch.py`](tools/firmware_menu_patch.py) 做高风险固件注入研究的离线 appFw 检查和补丁构建；它现在不写相机。
- [`tools/fx30_open_gate.py`](tools/fx30_open_gate.py) 调用 ArcaneLantern open-gate kit，提供 open gate 的检查、dump、apply、putback 和 dry-run。
- [`tools/arw_color_depth.py`](tools/arw_color_depth.py) 解析 ARW 并解码实际 RAW 样本验证色彩深度；元数据只作旁证，能区分 uncompressed、lossless compressed 和 Sony 有损 cRAW。

## 使用

推荐入口：

```bash
python3 fx30.py
```

交互菜单是两级数字输入，页面会清屏刷新：

```text
1. 下载 Zadig
2. 检查环境
3. 功能解锁
   ├─ PDT 注入
   │  ├─ PDT 检查和快照恢复
   │  ├─ 连拍菜单
   │  └─ RAW 菜单
   ├─ 固件注入
   │  └─ 高风险实验
   └─ OG 功能
4. 卸载 libusbK
0. 关闭
```

### Windows USB 驱动准备

Windows 侧用 Zadig 把相机两个 USB 设备绑定到 libusbK：

1. 运行 `python fx30.py`，选择 `1. 下载 Zadig`，在浏览器打开的官方页面下载 Zadig。
2. 连接相机，把相机 USB 模式设为海量存储器。
3. 打开 Zadig，在 `Options` 里启用 `List All Devices`。
4. 在设备列表选择 `054C:0E0E`，目标驱动选择 `libusbK`，点击 `Install Driver` 或 `Replace Driver`。
5. 在设备列表选择 `054C:0336`，同样安装 `libusbK`。
6. 安装完成后运行 `python fx30.py`，选择 `2. 检查环境`。

只做环境初始化：

```bash
python3 tools/fx30_tool.py --setup-only
```

非交互执行示例：

```bash
python3 tools/fx30_tool.py --env
python3 tools/fx30_tool.py raw probe
python3 tools/fx30_tool.py raw write-lossless --dry-run
python3 tools/fx30_tool.py burst probe
python3 tools/fx30_tool.py burst burst --dry-run
python3 tools/fx30_tool.py inspect probe
python3 tools/fx30_tool.py og plan
python3 tools/fx30_tool.py og apply --dry-run
```

写入命令需要显式确认。交互菜单会要求输入 `YES`，同时兼容 `Yes`、`yes`、`Y`、`y`；直接调用底层脚本时需要 `--yes`。执行完成或异常退出时，底层脚本会自动发送 `StopSenser` 退出服务模式。

完整流程见 [01 · 实验准备](docs/01-实验准备.md) 和 [02 · 具体实验步骤](docs/02-具体实验步骤.md)。

## 文档

- [01 · 实验准备](docs/01-实验准备.md)
- [02 · 具体实验步骤](docs/02-具体实验步骤.md)
- [03 · 边界与不要动的区域](docs/03-边界与不要动的区域.md)
- [04 · 原理补充](docs/04-原理补充.md)
- [05 · 待确认问题](docs/05-待确认问题.md)
- [06 · PDT 功能候选评估](docs/06-PDT功能候选评估.md)
- [07 · Open Gate 功能](docs/07-Open-Gate功能.md)

## 参考项目

`reference/` 使用 git submodule 固定到当前参考版本，我只把它们用于溯源和对照。

- [`reference/fx30-senser-map`](reference/fx30-senser-map) 记录 FX30 服务通道、PDT、连拍和 open gate 的实测过程，当前固定到 `800890b`。
- [`reference/fx30_fw`](reference/fx30_fw) 保存 FX30 6.01 固件解包和静态功能普查，当前固定到 `bfebe07`。
- [`reference/Sony-PMCA-RE`](reference/Sony-PMCA-RE) 是 Senser 认证、USB 协议和 backup 结构的上游实现，当前固定到 `a82f5ba`。
- [`reference/fx30-open-gate-test`](reference/fx30-open-gate-test) 是 ArcaneLantern 的 FX30 open-gate RAM patch kit。仓库只引入 reference，不修改其中代码；OG 工具使用前自动拉取上游 `main` 最新版。
- [`reference/fx30-qemu`](reference/fx30-qemu) 是 chocotan 的 FX30 QEMU 上游基础，当前固定到 `c518396`；本仓库的增强套件在 `qemu/kit/`。
- [`pilot/`](pilot/) 集中存放 Pilot 工具、QEMU 适配、二进制和验证记录；[`pilot/upstream`](pilot/upstream) 是上游子模块，固定到 `495970b`。
- [`reference/wildcard`](reference/wildcard) 是 Project Wildcard a6700 参考，当前固定到 `87605a3`。

克隆方式：

```bash
git clone --recurse-submodules git@github.com:fantangCK/fx30-fw-search.git
```

已克隆时：

```bash
git submodule update --init --recursive
```

## 版本边界

PDT 直写实验已在 **FX30 Ver.6.00** 上验证，脚本不按机器版本阻止注入。6.01 已对 PDT 写入增加内容校验，已有修改后的写入返回 `129` 的记录；网友测试同时报告 6.01 的连拍 PDT 注入依旧有效，本仓库还没有独立复测。脚本检测到 6.01 时会提示“无效果也正常”，具体功能按写入路径和实机结果分别判断。

菜单显隐研究和 PDT 直写分开处理。当前相机端固件注入链路尚未开放，脚本只做离线 `appFw.so` 检查和补丁构建，不重打包固件。

Open gate 和 PDT 直写也分开处理。公开 kit 只开放 FX30 6.01 的 4K open gate RAM patch；6.00 的验证配方缺少公开 payload，5.7K 状态未在 FX30 实机验证，二者当前只允许查看或 dry-run。

## 安全约束

- 操作对象限定为自有设备。
- 写入前保留完整 BK4/PDT 快照。
- 一次只改一个变量。
- 出现异常后先恢复，避免连续试错。
- 脚本禁止执行 `0x4003` FORMAT、`0x4006` FIRMUP。
