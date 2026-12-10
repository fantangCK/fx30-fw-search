# Pilot SD 卡部署与离线检查

`pilot/fx30_pilot.py` 是主机侧工具：管理 SD 卡上的 Pilot 模块、导出日志、核对本地固件哈希、读取 PDT 快照。它不需要 USB、Zadig 或 PMCA 环境。

边界：工具**不安装 Pilot 框架**，不连接相机，不写 AP、CP、固件或 WBI。相机必须已经装有兼容的 Pilot 框架；只把模块拷到 SD 卡不会让原厂固件加载它。

## 准备

- 使用 exFAT SD 卡，确认识别到的读卡器盘符。示例使用 `F:/`，不要照抄。
- 从可信来源取得与相机型号、固件版本、Pilot 框架匹配的 `.so` 和发布方 SHA-256。哈希只能证明文件内容，不能证明兼容性。
- 真机使用 `/pilot/modules.json`，模块放在 `/pilot/` 下。QEMU 专用的 `MODULES.JSN`、`MENUUI.SO` 或测试镜像不要用于真机。

```bash
git submodule update --init --recursive pilot/upstream
python pilot/fx30_pilot.py doctor
python pilot/fx30_pilot.py plan
```

## 部署模块

```powershell
$module = 'D:/downloads/pilot_menu_ui.so'
$sha = '<替换为可信来源提供的 64 位十六进制 SHA-256>'
python pilot/fx30_pilot.py sd-deploy "$module" --card F:/ --sha256 "$sha" --dry-run
python pilot/fx30_pilot.py sd-deploy "$module" --card F:/ --sha256 "$sha" --yes
python pilot/fx30_pilot.py sd-list --card F:/
```

`--dry-run` 校验模块大小、ELF 架构、哈希和目标路径，不创建文件。正式部署会：

- 保留其他模块及顺序。
- 备份现有清单和同名模块到 `pilot/local/sd-backups/`。
- 写入后回读核对模块哈希。

部署后安全弹出 SD 卡，再插到已关机的相机。

## 导出日志和回退

```powershell
python pilot/fx30_pilot.py sd-logs --card F:/
```

日志默认保存到 `pilot/local/sd-logs/`。如果没有日志，检查：

- 卡根路径是否正确。
- 相机是否已安装兼容框架。
- `/pilot/disable` 是否存在。

若要暂时禁止模块加载，可在相机关机后通过读卡器创建空文件 `/pilot/disable`。若要回退 SD 卡改动，用同一次部署生成的备份恢复清单和同名模块；此前没有对应文件时，移走本次新建文件即可。

## 离线固件检查

```bash
python pilot/fx30_pilot.py fw-check /path/to/appFw.so
```

输出大小、SHA-256 和 `reference-baseline` / `reference-patched` / `unknown`。上游 FX30 参考映射的固件版本标为 `unknown`；哈希命中不能作为真机兼容证明。

## 从 PDT 快照读取 RAW 和连拍

```bash
python pilot/fx30_pilot.py still-read /path/to/fx30-pdt.bin
```

输入必须是本地 FX30 BK4/PDT 快照，不是 `appFw.so` 或 ARW。命令校验快照长度和 BK4 校验和，并读取：

- RAW 压缩当前值：以单字节属性 `0x913a2` 为准，不从相邻数组推断。
- 驱动模式外部/内部枚举：两个值都匹配才显示命名预设。

快照读取不代表实际出片、位深、连拍速度或写卡性能已经验证。`RAW_BURST`、速度优先连拍等候选枚举仍标为实验项。
