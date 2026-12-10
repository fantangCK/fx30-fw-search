# QEMU 部署与操作

在 Windows + WSL2 中运行索尼 ILME-FX30 6.01 官方固件。最终效果是原厂菜单显示在 Windows 桌面窗口中，并通过按键注入链导航。

固件文件是索尼版权物，本仓库不提供。需要合法持有 FX30 6.01 官方更新包并自行提取。上游模拟器基础是 [chocotan/fx30-qemu](https://github.com/chocotan/fx30-qemu)（MIT）。

## 架构

```text
Windows 桌面 ← WSLg 窗口 ← qemu-system-aarch64（补丁版）
                                  ├─ FX30 官方内核
                                  ├─ bootin.elf → im.elf → appFw.so
                                  └─ 原厂菜单系统

keypad.py → /tmp/navq → navdriver.py → 串口 shell → guest fx30-input → 原厂输入回调
```

相机没有键盘输入设备。QEMU 窗口里的键鼠事件对相机无意义，所有操控都走注入链。

## 环境要求

- WSL2 Ubuntu 24.04。
- QEMU 需要 24GB guest 内存：`-m 24576`。
- `C:\Users\<你>\.wslconfig` 至少：

```ini
[wsl2]
memory=27GB
processors=16
```

- 每次启动新的 QEMU 实验前，在 Windows PowerShell 完整重启 WSL：

```powershell
wsl --shutdown
```

等待约 10 秒再打开 Ubuntu。隔夜或多次实验后的 WSL 可能积累 D-state 进程、`/proc` 抖动和 WSLg 衰竭。

## 编译 QEMU

在 WSL 内以 root 或 sudo 执行：

```bash
apt-get update && apt-get install -y build-essential ninja-build meson pkg-config \
  libglib2.0-dev libpixman-1-dev libgtk-3-dev libsdl2-dev libseccomp-dev \
  libfdt-dev python3 python3-venv clang lld dosfstools cpio gcc-aarch64-linux-gnu \
  zlib1g-dev libslirp0 git

git clone https://github.com/chocotan/fx30-qemu /root/fx30/fx30-qemu
```

下载 QEMU 11.1.2，应用上游三个索尼补丁，再编译 `aarch64-softmmu`。参考脚本：

```bash
qemu/build-qemu-wsl2.sh
```

产物按上游约定放在：

```text
/root/fx30/fx30-qemu/runtime/sources/qemu-11.1.2/build-sony-ui/qemu-system-aarch64
```

## 固件导入

准备索尼官方 ILME-FX30 6.01 更新包 `BODYDATA.DAT`：

```text
SHA256 33f287f322990b20796cafcd968d130fac04228f5b620b823f407b09a02428f9
```

把文件放到上游克隆约定的 firmware 目录后，在 **WSL 原生文件系统**执行：

```bash
cd /root/fx30/fx30-qemu/runtime/analysis
python3 fx30_import.py
```

成功标志类似：

```text
FX30_PREPARED ... files=4349
```

不要在 `/mnt/c`、`/mnt/e` 或 Windows 文件系统里解包/打包固件。权限位和符号链接会损坏，典型结果是 `Failed to execute /init (error -13)` 内核恐慌。

## 安装增强 kit

在 WSL 内：

```bash
cp -r /mnt/e/ProgramProject/Builder/fx30-fw-search/qemu/kit /root/fx30-kit
cd /root/fx30-kit
bash install.sh /root/fx30/fx30-qemu
```

kit 主要内容：

| 文件 | 作用 |
|---|---|
| `overlay/tools/patch-appfw-rawmenu.py` | RAW 菜单 v2 补丁器，三槽 15 字节 |
| `overlay/tools/stage-ui.py` | 打包器，支持 `FX30_RAW_MENU` / `FX30_APPFW_BURST` |
| `overlay/tools/run-ui.py` | 验收器 |
| `overlay/runtime/analysis/fx30_qemu.py` | 速度优化版 QEMU 配置 |
| `navdriver.py` | 队列式按键导航和帧转储 |
| `keypad.py` | 终端键盘映射 |
| `fx30-start*.sh` | 启动脚本 |
| `ppm2png.py` | PPM 转 PNG |

## 编译 guest 件并打包

```bash
cd /root/fx30/fx30-qemu
bash tools/build-ui.sh

# 基线
python3 tools/stage-ui.py

# RAW 菜单补丁
FX30_RAW_MENU=1 python3 tools/stage-ui.py

# 连拍菜单补丁
FX30_APPFW_BURST=1 python3 tools/stage-ui.py

# 组合；字节不重叠
FX30_APPFW_BURST=1 FX30_RAW_MENU=1 python3 tools/stage-ui.py
```

guest 件必须在 WSL 内编译。Windows/MSYS2 交叉产物可能把 `.interp` 写成 Windows 路径，guest 中表现为 `not found`。

若遇到 `Logical sector size is zero`，删除残次的 `runtime/analysis/simulation/ui-card.fat` 后重新打包。重建卡镜像时使用 32KB 簇（例如 `mkfs.vfat -F 32 -s 64`），否则相机扫 FAT 过慢，数据库初始化可能卡住。

## 启动和操控

Windows 侧可运行：

```text
qemu/fx30-start.bat
```

WSL 侧直接运行：

```bash
/root/fx30-start.sh
sudo python3 /root/keypad.py
```

启动通常需要 3–5 分钟。`console.log` 的关键标志：

```text
FX30_GUEST_READY
FULL_SOUND_OWNER_READY
FX30_SESSION_APP_STARTED
```

首屏像素映射对话框中，“取消”默认高亮，直接按一次回车。不要先按方向键把高亮移动到 OK；无传感器像素映射会卡死。

keypad 常用键：

| 键 | 功能 |
|---|---|
| 方向键 / `waxe` | 菜单方向 |
| 回车 | ENTER |
| `m` | MENU |
| `f` | Fn |
| `h` / `s` | 半按 / 全按快门 |
| `d` | 截图 |
| `p` | 探针，输出 `/root/probe.txt` |
| `q` | 退出 keypad |

每键会自动转储 `menu-runs/<run>/frame-*.ppm`。转换 PNG：

```bash
python3 ../../ppm2png.py .
```

队列还支持 `DUMP` 和 `IMLOG` 特殊命令。`IMLOG` 经串口读取 guest `/tmp/im.log` 中的标记日志，要求收到完整定界后才写入 run 目录；异常监视器下不应继续发送 shell 命令。RAMFX 的采集封装见 `ramfx/menu-back-probe.sh` 和 `ramfx/menu-back-collect.sh`。

开机宏写在 `/root/bootseq.txt`，用逗号分隔：

```bash
echo 'ENTER,MENU,LEFT,DOWN,RIGHT' > /root/bootseq.txt
```

## 已知限制

- QEMU 无 CMOS，不能验证真实出片。
- TCG 软模拟慢，按键响应通常为数秒。
- `smp>1` 已验证会拖慢串口往返，不要作为提速手段。
- 多轮菜单操作可能遇到上游未解的 `vpool_alloc` 渲染停顿。
- 索尼内核在 QEMU 下可能触发 `mm/slab.c:2984` 并进入异常监视器；这是环境性问题，不能直接归因于某个菜单补丁。
- `Backup_save=0` 时菜单设置不跨重启持久化。
- guest 输入桥仍有键码白名单；非白名单按键不会到达相机。

## 故障排查

按这个顺序检查：

1. WSL 是否完整重启，内存是否充足，是否只跑一个 QEMU 实例。
2. initrd 是否为 plain `newc` cpio，不要 gzip。
3. 固件解包和打包是否在 WSL 原生 ext4 中完成。
4. `.sh` / `.py` 是否带 CRLF；必要时在 WSL 中执行 `sed -i 's/\r$//'`。
5. `ui-card.fat` 是否为全零残次文件。
6. 是否有旧 `navdriver` 偷吃 `/tmp/navq`。
7. `console.log` 是否进入 `Exception>` 或出现 `kernel BUG at mm/slab.c:2984`。

杀进程时避免匹配自身：

```bash
pkill -f 'navdriv[e]r'
pkill -f 'qemu-system-aarc[h]64'
```

后台驻留使用：

```bash
setsid nohup ... </dev/null
```

Windows 与 WSL 之间拷贝文件后用 `ls` 验证目标确实存在；`/mnt/e` 偶发静默失败。

## 真机部署警告

QEMU 验证只说明菜单链、取值链或运行时内存行为。真机固件补丁是另一条高风险路线：任何固件修改后必须清理 WBI（Warm Boot Image），否则相机可能从旧快照恢复。仓库不提供相机端固件刷写步骤。
