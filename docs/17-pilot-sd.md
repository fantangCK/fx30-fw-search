# FX30 Pilot：SD 卡部署与离线检查

`python fx30.py` 的主菜单 **5. Pilot SD 卡与离线检查**提供部署预览、模块列表、日志导出和本地固件哈希核对。也可以直接运行 `tools/fx30_pilot.py`，不需要 USB、Zadig 或 PMCA 环境。这个工具不安装 Pilot 框架，不连接相机，也不写 AP、CP 或 WBI。

## 准备

- 相机必须已经装有兼容的 Pilot 框架。仅把模块拷到 SD 卡不会让原厂固件加载它。
- 使用 exFAT SD 卡；确认读卡器盘符。以下用 `F:/` 作示例，不要照抄盘符。
- 从可信来源取得与相机型号、固件版本及 Pilot 框架匹配的 `.so` 和发布方提供的 SHA-256。哈希验证只能确认文件内容，不证明兼容性。
- 真机使用 `/pilot/modules.json`，模块放在 `/pilot/` 下。不要把 QEMU 的 `MODULES.JSN`、`MENUUI.SO` 或测试镜像当作真机部署件。

```powershell
git submodule update --init --recursive reference/pilot-fx30
python tools/fx30_pilot.py doctor
python tools/fx30_pilot.py plan
```

## 部署和检查

```powershell
$module = 'D:/downloads/pilot_menu_ui.so'
$sha = '<替换为可信来源提供的 64 位十六进制 SHA-256>'
python tools/fx30_pilot.py sd-deploy "$module" --card F:/ --sha256 "$sha" --dry-run
python tools/fx30_pilot.py sd-deploy "$module" --card F:/ --sha256 "$sha" --yes
python tools/fx30_pilot.py sd-list --card F:/
```

预览校验模块大小、ELF 架构和哈希并显示目标，不创建文件；正式部署仍会校验卡上清单和备份路径。正式部署保留其他模块及其顺序，备份现有清单和同名模块到 `dumps/pilot-real/sd-backups/` 下的独立目录，并回读核对模块哈希。新卡没有 `modules.json` 时可以直接部署；`sd-list` 需要清单已存在。

部署后安全弹出 SD 卡，再插到已关机的相机。测试后用读卡器导出日志：

```powershell
python tools/fx30_pilot.py sd-logs --card F:/
```

日志默认保存在 `dumps/pilot-real/sd-logs/`。如果没有日志，先检查卡根路径、框架是否已安装，以及 `/pilot/disable` 是否存在。若需要暂时禁止模块加载，可在相机关机后通过读卡器创建空文件 `/pilot/disable`。若需要回退 SD 卡改动，可在读卡器上用同一次部署生成的备份恢复清单和同名模块；此前没有对应文件时，移走本次新建的文件即可。

## 固件与验证边界

```powershell
python tools/fx30_tool.py pilot fw-check 'D:/dumps/appFw.so'
```

该命令只读取本地文件，返回大小、SHA-256 和 `reference-baseline`、`reference-patched` 或 `unknown`；`unknown` 返回退出码 `1`。上游 FX30 参考映射的固件版本标为 `unknown`，命中哈希不能作为 FX30 6.01 真机兼容证明。

此前在 QEMU 确认的是 44/56「操作カスタマイズ」页显示 Pilot 入口。子页面、真实 SD 卡加载及真机执行尚未验证。本文不提供真机固件安装或恢复步骤。
