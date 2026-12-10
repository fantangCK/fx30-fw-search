# FX30 Pilot：SD 卡部署与离线检查

`python fx30.py` 的主菜单 **5. Pilot SD 卡与离线检查**提供部署预览、模块列表、日志导出和本地固件哈希核对。也可以直接运行 `pilot/fx30_pilot.py`，不需要 USB、Zadig 或 PMCA 环境。这个工具不安装 Pilot 框架，不连接相机，也不写 AP、CP 或 WBI。

## 准备

- 相机必须已经装有兼容的 Pilot 框架。仅把模块拷到 SD 卡不会让原厂固件加载它。
- 使用 exFAT SD 卡；确认读卡器盘符。以下用 `F:/` 作示例，不要照抄盘符。
- 从可信来源取得与相机型号、固件版本及 Pilot 框架匹配的 `.so` 和发布方提供的 SHA-256。哈希验证只能确认文件内容，不证明兼容性。
- 真机使用 `/pilot/modules.json`，模块放在 `/pilot/` 下。不要把 QEMU 的 `MODULES.JSN`、`MENUUI.SO` 或测试镜像当作真机部署件。

```powershell
git submodule update --init --recursive pilot/upstream
python pilot/fx30_pilot.py doctor
python pilot/fx30_pilot.py plan
```

## 部署和检查

```powershell
$module = 'D:/downloads/pilot_menu_ui.so'
$sha = '<替换为可信来源提供的 64 位十六进制 SHA-256>'
python pilot/fx30_pilot.py sd-deploy "$module" --card F:/ --sha256 "$sha" --dry-run
python pilot/fx30_pilot.py sd-deploy "$module" --card F:/ --sha256 "$sha" --yes
python pilot/fx30_pilot.py sd-list --card F:/
```

预览校验模块大小、ELF 架构和哈希并显示目标，不创建文件；正式部署仍会校验卡上清单和备份路径。正式部署保留其他模块及其顺序，备份现有清单和同名模块到 `pilot/local/sd-backups/` 下的独立目录，并回读核对模块哈希。新卡没有 `modules.json` 时可以直接部署；`sd-list` 需要清单已存在。

部署后安全弹出 SD 卡，再插到已关机的相机。测试后用读卡器导出日志：

```powershell
python pilot/fx30_pilot.py sd-logs --card F:/
```

日志默认保存在 `pilot/local/sd-logs/`。如果没有日志，先检查卡根路径、框架是否已安装，以及 `/pilot/disable` 是否存在。若需要暂时禁止模块加载，可在相机关机后通过读卡器创建空文件 `/pilot/disable`。若需要回退 SD 卡改动，可在读卡器上用同一次部署生成的备份恢复清单和同名模块；此前没有对应文件时，移走本次新建的文件即可。

## 固件与验证边界

```powershell
python tools/fx30_tool.py pilot fw-check 'D:/dumps/appFw.so'
```

该命令只读取本地文件，返回大小、SHA-256 和 `reference-baseline`、`reference-patched` 或 `unknown`；`unknown` 返回退出码 `1`。上游 FX30 参考映射的固件版本标为 `unknown`，命中哈希不能作为 FX30 6.01 真机兼容证明。

此前在 QEMU 确认的是 44/56「操作カスタマイズ」页显示 Pilot 入口。子页面、真实 SD 卡加载及真机执行尚未验证。本文不提供真机固件安装或恢复步骤。

## 从 FX30 快照读取 RAW 和连拍

在 Pilot 子菜单选 **7. PILOT: still-read**，或运行：

```powershell
python tools/fx30_tool.py pilot still-read 'D:/dumps/fx30-pdt.bin'
```

输入是本地 FX30 BK4/PDT 快照，不是 `appFw.so` 或 ARW。命令校验快照长度及 BK4 校验和，但不会自动识别机型或固件。它同时读取原厂驱动模式的外部和内部枚举；只有两个值都匹配才显示命名预设。RAW 压缩以当前值的单字节属性为准，不从相邻数组推断。

| 能力 | 证据 | 现在能做什么 |
| --- | --- | --- |
| 普通连拍 | sensor-map 记录 6.00 实机连拍；6.01 的菜单验收与实际张数、帧率和写卡性能是两回事 | 读取驱动档位，不宣称测得帧率 |
| 有损压缩、无损压缩、无压缩 RAW | [RAW oracle](../docs/16-oracle-writeset-result.md) 测得无损压缩的当前值，并记录真机无损出片；其他值不能仅凭同一枚举表认定出片 | 读取压缩设置，不推断实际 ARW 编码或位深 |
| 普通连拍 + RAW 格式 | 连拍档位与 RAW 压缩是不同设置；快照并不证明实际录制格式已设为 RAW | 同时报告两者，不把它们合成一个已验收的「RAW 连拍」开关 |
| `RAW_BURST`、速度优先连拍 | 候选枚举配对尚未验收 | 匹配时明确标 `EXPERIMENTAL`；不启用 |

### A6700 模块不能按一个偏移移植

`reference/fx30-senser-map/docs/11-drive-mode-ids.md` 对比的是 FX30 6.00 和 A6700 2.00。驱动属性的差异按属性族变化，有些 A6700 选项没有 FX30 对应项。BKID、PDT 文件偏移和 `appFw.so` 的运行时地址是三种不同的坐标。

- `video_modes` 用 A6700 专有的模式字段、序列函数和视频格式表；FX30 的 Open Gate 证据不等于这些调用已移植。
- `shutter_angle` 除曝光读值外还依赖菜单/显示状态和回调；移植要先逐字段确认 FX30 的语义、单位和模式枚举。
- `desqueeze`、`pilot_canvas` 和 `pplut_still` 依赖显示或图像管线接口，不能从驱动模式表推出兼容性。

本次只实现主机侧快照读取。机内模块仍需要逐固件验证只读访问器及菜单显示，再单独确认 RAW 出片和连拍表现；不能把 QEMU 菜单选中视为传感器、位深或写卡通过。
