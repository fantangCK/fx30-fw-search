# Open Gate

FX30 Open Gate 使用 RAM patch：写相机运行内存，不写固件分区，不写 PDT/BK4。拔电池 10 秒后恢复 stock。

本仓库整合两个上游来源：

- `reference/fx30-open-gate-test`：公开 kit，包含 payload、guard、自测、apply/putback 工具。
- `reference/fx30-senser-map`：FX30 6.00/6.01 真机适配和录制验证记录。

## 支持范围

| 固件/模式 | 状态 | 本仓库入口 |
|---|---|---|
| FX30 6.01 4K | 公开 kit 支持，输出 3840×2560 | `og apply` / `og putback` |
| FX30 6.00 | 上游验证过 custom payload | 不开放写入 |
| FX30 6.01 HS 50p | 上游验证过 custom payload | 不开放写入 |
| 5.7K 5760×3840 | 未在 FX30 实机验证 | 只允许 dry-run/selftest |

6.00 的 `N102/N97` 和 6.01 HS 50p 的 `N100` 不在公开 kit 中。本仓库不伪造缺失 payload，也不把它们拼进写入流程。

## 使用

交互入口：

```bash
python fx30.py
```

非交互命令：

```bash
python tools/fx30_tool.py og plan
python tools/fx30_tool.py og check --firmware 6.01
python tools/fx30_tool.py og dump --firmware 6.01
python tools/fx30_tool.py og apply --dry-run
python tools/fx30_tool.py og apply --yes
python tools/fx30_tool.py og putback --yes
```

`plan` 不连接相机；`check` 和 `dump` 只读；`apply --dry-run` 本地模拟；`apply --yes` 才写相机 RAM。

## 执行前状态

公开 kit 的 4K Open Gate 按 FX30 6.01 设计。执行前：

1. 相机电量充足。
2. 文件格式设为 XAVC S 4K。
3. 帧率使用 24p；PAL 机器用 25p。
4. 关闭 S&Q。
5. 关闭 Proxy Recording。
6. 从 STILL 状态开始。
7. 如果之前跑过 Open Gate，先拔电池 10 秒冷启动。
8. 执行过程中保持相机开机，不拔电池。

先录 XAVC S 4K，确认画面、颜色和文件头正常后，再考虑 XAVC HS。

## 判断和限制

- RAM patch 断电失效。
- 电源开关关机约 10 秒可能造成 AP/CP 状态不一致；重新执行前先拔电池 10 秒。
- 机内回放 Open Gate 片段有冻结风险，优先在电脑上检查文件。
- XML sidecar 仍可能写 3840×2160/16:9；以 MP4 正片头为主要判断对象。
- HDMI、S&Q、60/120p、HD、Proxy、长录和自动对焦边缘区域都需要单独验证。
- guard 会检查目标内存是否仍是 stock；不符时停止。每个 write step 写后读回，异常时撤销本步骤。
