# 06 · PDT 功能候选评估

## 分级标准

- A 级：已有实机验证。可以做默认功能。
- B 级：静态表和枚举关系完整。可以做显式实验功能。
- C 级：只有共享代码或错误对照。不做写入入口。

## A 级：已经能做

### 1. 隐藏连拍

状态：已实机验证。

写法：

```text
0x8EF80 = 0x01
0x91690 = 0x01
```

两个字节必须成对写。脚本入口：

```bash
python3 tools/fx30_tool.py burst burst --dry-run
python3 tools/fx30_tool.py burst burst --yes
```

回滚：

```bash
python3 tools/fx30_tool.py burst single --yes
```

### 2. PDT 结构检查和快照差分

状态：只读。已加入 `pdt_inspect.py`。

用途：

- 检查 BK4 bank 校验和
- 解析属性表
- 查看 RAW / 连拍 / pixel-shift / movie format 相关属性
- 对比两份快照
- 用菜单差分发现新的 PDT 字段

命令：

```bash
python3 tools/fx30_tool.py inspect probe
python3 tools/fx30_tool.py inspect check dumps/example.bin --features
python3 tools/fx30_tool.py inspect compare before.bin after.bin --gap 2
python3 tools/fx30_tool.py inspect props dumps/example.bin --lo 0x02cf0000 --hi 0x02cfffff
```

这是后续功能开发的基础设施。先改一个菜单项。再抓 before/after。再过滤运行时噪声。比直接猜偏移可靠。

## B 级：可以实验，但不能当成已验证功能

### 1. Lossless RAW

状态：PDT 持久化已实机确认；不改菜单无法实际使用。

目标：`0x02CF01D4` index0，`05 -> 01`。

入口已经存在：

```bash
python3 tools/fx30_tool.py raw write-lossless --dry-run
```

### 2. 其他驱动模式枚举

状态：枚举表存在。配对关系是推断。未实机验证。

已加入实验 preset，必须同时加 `--experimental` 和 `--yes`：

```bash
python3 tools/fx30_tool.py burst speed-priority --dry-run --experimental
python3 tools/fx30_tool.py burst raw-burst --dry-run --experimental
python3 tools/fx30_tool.py burst burst-self10 --dry-run --experimental
python3 tools/fx30_tool.py burst burst-self2 --dry-run --experimental
python3 tools/fx30_tool.py burst burst-self5 --dry-run --experimental
```

当前推测配对：

| preset | `0x8EF80` | `0x91690` | 语义 |
|---|---:|---:|---|
| `speed-priority` | `0x04` | `0x03` | 速度优先连拍 |
| `raw-burst` | `0x05` | `0x15` | RAW burst |
| `burst-self10` | `0x09` | `0x07` | 10 秒连续自拍 |
| `burst-self2` | `0x0D` | `0x07` | 2 秒连续自拍 |
| `burst-self5` | `0x0E` | `0x07` | 5 秒连续自拍 |

交互菜单的“固件注入解锁”区已加入 `speed-priority`、`raw-burst`、`burst-self2`。这些项目仍是未验证实验项。

交互菜单还加入了 `timer2`。上游标注为“实测过该组合”；`single` 和 `burst` 才是明确验证写入效果的组合。

这些不是默认菜单项。每次只测一个。失败后先回滚 single。

## C 级：不要做写入入口

### 1. Pixel shift

上游已实机撞到 boot loop。表现：拍照模式初始化、IBIS/传感器动作、黑屏、重启。恢复靠 RAM-only snapshot restore + 拔电池冷启动。

结论：只保留只读检查。不写。

### 2. XAVC HS 8K

FX30 传感器约 26 MP。8K UHD 需要约 33 MP。共享代码存在，但硬件输出不成立。

结论：只保留只读证据。不写。

### 3. 菜单显示连拍

PDT 能开启隐藏连拍。菜单是否显示连拍不是同一个问题。大量 PDT 字节已实机排除。菜单列表主要由 appFw 运行时对象控制。

结论：不属于“仅 PDT 可实现”。不继续做 PDT 菜单开关。

### 4. Open gate

上游成果依赖 RAM patch 和编码器参数。不是 PDT 字段写入。

结论：排除。

### 5. 连拍速度档三组 7 字节

早期文档认为 `0x91700 / 0x918B9 / 0x91E90` 是速度档。后续 `fx30_fw` 复核认为这些 7 字节等值组是 PDT 打包对齐巧合。两类证据冲突。

结论：先不写。用 `inspect compare` 做菜单差分后再决定。

## 下一步开发顺序

1. 用 `inspect compare` 建立“菜单设置 -> PDT 偏移”的差分数据库。
2. 先验证 B 级驱动模式 preset。每个 preset 单独冷启动。
3. lossless RAW 转入菜单/应用层解锁研究。
4. 对每个新字段记录：偏移、属性 id、cap、before/after、是否冷启动保持、是否可回滚。
5. 只有实机通过后才移动到 A 级。

## 固件注入研究边界

连拍菜单显隐已有上游 7 字节 appFw 补丁和真机菜单验收。当前仓库只开放离线检查和离线补丁构建，未开放相机端部署。RAW 设置菜单显隐没有已验证补丁，当前只有研究状态说明。
