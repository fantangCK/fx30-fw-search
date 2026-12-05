# fx30-fw-search

FX30 固件调查笔记。当前主线：**不修改固件，只修改 PDT，验证 FX30 6.00 能否输出 lossless compressed RAW**。

本仓库只保存文档、实验脚本和参考资料索引。仓库不保存固件二进制、PDT/BK4 备份、机身唯一信息、解密后的完整分区。

## 当前结论

无损压缩 RAW 有实验价值。真机验证还没有完成。

现有依据分三层：

1. FX30 6.01 的应用层包含完整 RAW type 模型。`LOSSLESS`、`LOSSLESS_L/M/S`、`STILL_RAW_FORMAT_LLC` 都存在。
2. PDT/BK4 中已经存在持久化 RAW type 属性。出厂值是 compressed。
3. FX30 CP 固件包含 LLC 控制代码。关键区域与 A6700 高度一致。

下一步很直接。先改一个 PDT 字段。再拍一张 RAW。最后检查 ARW 元数据。

## 脚本

- [`fx30.py`](fx30.py)：根目录 Python 数字交互入口
- [`tools/fx30_tool.py`](tools/fx30_tool.py)：功能整合和非交互转发入口。自动创建 `.venv`、安装依赖、初始化 PMCA
- [`tools/pdt_lossless_raw.py`](tools/pdt_lossless_raw.py)：lossless RAW 的 PDT 最小实验
- [`tools/fx30_burst_write.py`](tools/fx30_burst_write.py)：隐藏连拍的双字段 PDT 实验
- [`tools/pdt_common.py`](tools/pdt_common.py)：共享的 Senser 认证、HASP、版本闸门、BK4 校验和、PDT 读写和读回验证
- [`tools/pdt_inspect.py`](tools/pdt_inspect.py)：只读 BK4 结构检查、功能属性查看、快照差分
- [`tools/check_env.py`](tools/check_env.py)：一键环境检测
- [`tools/uninstall-libusbk.ps1`](tools/uninstall-libusbk.ps1)：Windows 卸载 libusbK 驱动包
- [`tools/firmware_menu_patch.py`](tools/firmware_menu_patch.py)：高风险固件注入研究的离线 appFw 检查/补丁工具

推荐入口：

```bash
python3 fx30.py
```

交互菜单是两级数字输入，页面会清屏刷新：

```text
1. 下载 Zadig（打开官网）
2. 检查环境
3. 功能解锁
   ├─ PDT 注入
   └─ 固件解锁
4. 卸载 libusbK
0. 关闭
```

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
```

写入命令仍需显式确认。交互菜单会要求输入 `YES`，同时兼容 `Yes`、`yes`、`Y`、`y`；直接调用底层脚本时需要 `--yes`。

执行完成或异常退出时，底层脚本会自动发送 `StopSenser` 退出服务模式。


完整流程见 [01 · 实验准备](docs/01-实验准备.md) 和 [02 · 具体实验步骤](docs/02-具体实验步骤.md)。

## 文档

- [01 · 实验准备](docs/01-实验准备.md)
- [02 · 具体实验步骤](docs/02-具体实验步骤.md)
- [03 · 边界与不要动的区域](docs/03-边界与不要动的区域.md)
- [04 · 原理补充](docs/04-原理补充.md)
- [05 · 待确认问题](docs/05-待确认问题.md)
- [06 · PDT 功能候选评估](docs/06-PDT功能候选评估.md)

## 参考项目

`reference/` 使用 git submodule 固定到当前参考版本。它们只作溯源和对照。

- [`reference/fx30-senser-map`](reference/fx30-senser-map) — FX30 服务通道、PDT、连拍、open gate 实测记录。当前固定到 `800890b`
- [`reference/fx30_fw`](reference/fx30_fw) — FX30 6.01 固件解包和静态功能普查。当前固定到 `bfebe07`
- [`reference/Sony-PMCA-RE`](reference/Sony-PMCA-RE) — Senser 认证、USB 协议、backup 结构的上游实现。当前固定到 `a82f5ba`

克隆方式：

```bash
git clone --recurse-submodules git@github.com:fantangCK/fx30-fw-search.git
```

已克隆时：

```bash
git submodule update --init --recursive
```

## 版本边界

实验设备按 **FX30 Ver.6.00** 设计。

6.01 已对 PDT 直写做内容校验。修改后的写入会返回 `129`。本仓库的 PDT 直写方案不适用于 6.01。

本阶段不采用 `appFw.so` 补丁。也不重打包固件。先把 PDT 路线验证清楚。

## 安全约束

- 只在自有设备上操作。
- 写入前必须保留完整 BK4/PDT 快照。
- 一次只改一个变量。
- 出现异常后先恢复。
- 不连续试错。
- 不执行 `0x4003` FORMAT、`0x4006` FIRMUP。
