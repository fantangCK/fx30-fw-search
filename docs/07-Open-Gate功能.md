# 07 · Open Gate 功能

## 实现路线

FX30 open gate 使用 RAM patch。它写相机运行内存，不写固件分区，不写 PDT/BK4。拔电池 10 秒后恢复 stock。

本仓库整合两个上游来源：

- ArcaneLantern/fx30-open-gate-test：公开 kit，包含 pin 住的 payload、guard、模拟自测、apply/putback 工具。本仓库只引用它，不修改其中代码；工具使用前自动拉取上游 `main` 最新版。
- t2r05/fx30-senser-map：FX30 6.00/6.01 真机适配和录制验证记录。

## 当前开放范围

| 固件 | 状态 | 本仓库入口 |
|---|---|---|
| FX30 6.01 | 公开 kit 支持 4K open gate，输出 3840×2560 | `OG: apply` / `OG: putback` |
| FX30 6.00 | `fx30-senser-map` 验证过 `N102 -> L5 -> L16 -> N97` | 暂不开放写入 |
| FX30 6.01 HS 50p | `fx30-senser-map` 验证过 `L5 + L16 + N100 + S16` | 暂不开放写入 |
| 5.7K 5760×3840 | 公开 kit 标注 NOT RUN ON ANY FX30 | 只允许 dry-run/selftest |

6.00 的 `N102/N97` 和 6.01 50p 的 `N100` 都是本地 relink/custom payload。它们不在公开 kit 中。本仓库不伪造这些 payload，也不把缺失文件拼进写入流程。

## 菜单入口

```text
OG: plan              查看 open gate 实现方式、版本边界和安全步骤
OG: check             只读检查 open gate 内存补丁状态
OG: dump              只读导出传感器、编码器和屏幕状态
OG: apply --dry-run   模拟 4K open gate 补丁流程，不写入相机
OG: apply             写入 4K open gate RAM 补丁
OG: putback           撤销 open gate RAM 补丁
```

非交互命令：

```bash
python3 tools/fx30_tool.py og plan
python3 tools/fx30_tool.py og apply --dry-run
python3 tools/fx30_tool.py og check --firmware 6.01
python3 tools/fx30_tool.py og dump --firmware 6.01
python3 tools/fx30_tool.py og apply --yes
python3 tools/fx30_tool.py og putback --yes
```

## 执行前状态

公开 kit 的 4K open gate 按 FX30 6.01 设计。执行前按上游流程准备：

1. 相机电量充足。
2. 文件格式先设为 XAVC S 4K。
3. 帧率先用 24p；PAL 机器用 25p。
4. S&Q 关闭。
5. Proxy Recording 关闭。
6. 从 STILL 状态开始。
7. 如果之前跑过 open gate，先拔电池 10 秒冷启动。
8. 执行过程中保持相机开机，不拔电池。

先录 XAVC S 4K。确认画面、颜色和文件头正常后，再考虑 XAVC HS。

## 已验证事实

`fx30-senser-map` 在 FX30 6.00 上记录过 25p、50p AVC、50p HS 三档 3:2 open gate 出片，分辨率 3840×2560，满幅零裁切、零丢帧。该结果使用 custom `N102` 编码器 payload，当前公开 kit 不包含它。

`fx30-senser-map` 在 FX30 6.01 上记录过 XAVC HS 4K 50p 10-bit 4:2:0 open gate，25 条成片，分辨率 3840×2560。该结果使用 custom `N100` 编码器 payload，当前公开 kit 也不包含它。

公开 kit 的 guard 会检查目标内存是否仍是 stock。不符时停止。每个 write step 使用 pinned library，写后读回，异常时撤销本步骤。

## 已知限制

- RAM patch 断电失效。
- 电源开关关机约 10 秒后可能造成 AP/CP 状态不一致；重新执行前先拔电池 10 秒。
- 机内回放 open gate 片段有冻结风险，先在电脑上检查文件。
- XML sidecar 仍可能写 3840×2160/16:9，MP4 正片头才是主要判断对象。
- HDMI、S&Q、60/120p、HD、Proxy、长录、自动对焦边缘区域都需要单独验证。
- 5.7K 状态未在任何 FX30 实机跑通，本仓库不开放实机写入。
