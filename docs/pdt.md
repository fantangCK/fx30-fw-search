# PDT 注入与快照恢复

本文合并原 PDT 准备、实验步骤、边界和 oracle 结果。当前 RAW 写入目标以 oracle 实测为准：**单字节 `0x913a2`**，不是旧文档中的数组 `0x913a4`。

PDT 工具只写 BK4/PDT 设置区，不写固件分区，不使用 `0x4003 FORMAT` 或 `0x4006 FIRMUP`。

## 1. 安全规则

- 只操作自己的设备。
- 写入前必须保留完整快照；脚本会自动保存到 `dumps/`。
- 先 `--dry-run` 确认差异，再加 `--yes` 实写。
- 一次只改一个变量；异常后先恢复，不连续试错。
- 写后需要冷启动：拔 USB、取电池、等待至少 30 秒、装回电池再开机。
- 完整快照恢复优先于手写字节回滚。

## 2. 环境准备

```bash
git clone --recurse-submodules git@github.com:fantangCK/fx30-fw-search.git
cd fx30-fw-search
python tools/fx30_tool.py --setup-only
python tools/fx30_tool.py --env
```

Windows 还需要用 Zadig 给两个 USB 设备安装 libusbK：

- `054C:0E0E`
- `054C:0336`

相机 USB 模式设为“海量存储器”。推荐通过 `python fx30.py` 或 `python fx30_flash.py` 进入交互菜单；首次运行会自动准备 `.venv` 和 PMCA submodule。

## 3. RAW 压缩类型

### 当前结论

QEMU oracle 差分测得：原厂菜单 setter 选择无损压缩时，唯一写入目标是：

| 项 | 值 |
|---|---|
| BKID | `0x02cf01d3` |
| PDT 文件偏移 | `0x913a2` |
| compressed 出厂值 | `05` |
| lossless compressed | `01` |
| uncompressed | `00`（实验项） |

相邻数组 `0x913a4..0x913a7`（BKID `0x02cf01d4`）在原厂 setter 写入时保持 `05050505` 不变。早期 6.00 实验把数组 index0 写成 `01`，阴性结果的根因是**目标属性写错**。

无损压缩已通过真机出片验证。无压缩使用同一偏移写入 `00`，但仍按实验项处理。

### 检查和写入

```bash
python tools/pdt_lossless_raw.py probe
python tools/pdt_lossless_raw.py write-lossless --dry-run
python tools/pdt_lossless_raw.py write-lossless --yes
```

恢复出厂 compressed：

```bash
python tools/pdt_lossless_raw.py write-compressed --yes
```

实验性无压缩：

```bash
python tools/pdt_lossless_raw.py write-uncompressed --dry-run
python tools/pdt_lossless_raw.py write-uncompressed --yes
```

写入后冷启动，拍摄一张单张 RAW。

### 验证 ARW

元数据快速检查：

```bash
exiftool -RAWFileType -FileFormat -BitsPerSample -Compression image.ARW
```

全量解码检查（压缩格式需先构建解码器）：

```bash
python tools/arw_check.py image.ARW
```

文件体积只能作辅助判断；优先看实际编码和解码结果。加 `--quick` 可改用 Python 抽样，不需要构建解码器。构建步骤见 [ARW 验证工具](../tools/arw/README.md)。

## 4. 隐藏连拍

连拍必须成对写两个字段：

| preset | `0x8EF80` | `0x91690` | 状态 |
|---|---:|---:|---|
| `single` | `00` | `00` | 回滚组合，有实机验证记录 |
| `burst` | `01` | `01` | 隐藏连拍，有实机验证记录 |
| `bracket` | `02` | `09` | 观察到配对，写入未验证 |
| `timer2` | `08` | `05` | 观察到配对 |
| `timer5` | `0C` | `05` | 推断 |
| `timer10` | `07` | `05` | 推断 |
| `speed-priority` | `04` | `03` | 实验项 |
| `raw-burst` | `05` | `15` | 实验项 |
| `burst-self10` | `09` | `07` | 实验项 |
| `burst-self2` | `0D` | `07` | 实验项 |
| `burst-self5` | `0E` | `07` | 实验项 |

常用命令：

```bash
python tools/fx30_burst_write.py probe
python tools/fx30_burst_write.py burst --dry-run
python tools/fx30_burst_write.py burst --yes
python tools/fx30_burst_write.py single --yes
```

实验 preset 必须显式加 `--experimental`：

```bash
python tools/fx30_burst_write.py speed-priority --dry-run --experimental
python tools/fx30_burst_write.py raw-burst --dry-run --experimental
python tools/fx30_burst_write.py burst-self2 --dry-run --experimental
```

每次只测试一个 preset。失败后先恢复 `single`，必要时恢复完整快照。

## 5. PDT 检查和差分

只读检查：

```bash
python tools/pdt_inspect.py probe
```

离线快照检查：

```bash
python tools/pdt_inspect.py check dumps/example.bin --features
python tools/pdt_inspect.py props dumps/example.bin --lo 0x02cf0000 --hi 0x02cfffff
```

菜单差分：

```bash
python tools/pdt_inspect.py compare before.bin after.bin --gap 2
```

推荐流程：先抓 before，相机菜单只改一个设置，再抓 after。运行时噪声要结合多组差分过滤，不能凭单次差异直接写新字段。

## 6. 快照恢复

优先恢复完整快照：

```bash
python tools/pdt_lossless_raw.py restore dumps/pdt_before_YYYYMMDD_HHMMSS.bin --dry-run
python tools/pdt_lossless_raw.py restore dumps/pdt_before_YYYYMMDD_HHMMSS.bin --yes
```

恢复后同样需要冷启动。若无法确认快照来源或完整性，不要写。

## 7. 版本和边界

- FX30 6.00 与 6.01 的写入校验行为按字段和路径分别判断；不能用“6.01 全部可写”或“6.01 全部不可写”概括。
- 写入返回 `129`、读回不一致、冷启动后值被恢复或相机行为异常时，停止扩展测试并恢复。
- 不要把 BKID、BK4 属性号、PDT 文件偏移和运行时内存地址混用。
- RAW PDT 注入不依赖菜单显隐补丁；两者是不同路线。
- Pixel shift、XAVC HS 8K、仅 PDT 菜单显隐不要作为写入目标。
- `0x02CF0104`、slot1/slot2 RAW 数组等语义未完全确认的字段不要顺手同写。

## 8. 故障处理

`[FAIL]` 后不要连续重试。按顺序检查：

1. USB 驱动和相机 USB 模式。
2. PMCA submodule 是否完整。
3. 固件版本和快照长度/校验和。
4. 是否使用了旧文档中的数组目标 `0x913a4`。
5. 是否有写前完整快照可恢复。
