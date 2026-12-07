# FX30 QEMU 模拟器完整部署指南（WSL2 + WSLg）

在 Windows 上通过 WSL2 运行索尼 ILME-FX30 6.01 官方固件的完整流程。
最终效果：相机原厂 UI 实时显示在 Windows 桌面窗口中，可用键盘注入按键导航菜单，
可验证隐藏菜单补丁（连拍速度、RAW 文件类型等）。

**版权声明**：固件文件（BODYDATA.DAT、appFw.so、内核、Backup.bin 等）是索尼版权物，
本仓库不包含任何固件二进制。你需要合法持有 FX30 6.01 官方固件更新包并自行提取。
上游模拟器基础为 [chocotan/fx30-qemu](https://github.com/chocotan/fx30-qemu)（MIT）。

## 总体架构

```
Windows 桌面 ◄── WSLg 窗口 ──┐
                             │  QEMU (GTK显示)
按键注入: keypad.py ──► /tmp/navq ──► navdriver ──► 串口shell ──► guest内 fx30-input
                                        │
                                     qemu-system-aarch64 (补丁版)
                                        ├─ FX30 官方内核 4.9.337
                                        ├─ bootin.elf → im.elf → appFw.so (可打补丁)
                                        └─ 原厂菜单系统真实运行
```

## 一、准备 WSL2 环境

```powershell
# Windows PowerShell (管理员): 安装 Ubuntu 24.04
wsl --install Ubuntu-24.04
# 或导入 ubuntu-base rootfs (参考上游/本仓库历史)
```

内存要求：QEMU 需要 **24GB 客户内存**（`-m 24576`）。编辑 `C:\Users\<你>\.wslconfig`：

```ini
[wsl2]
memory=27GB
processors=16
```

然后 `wsl --shutdown` 重启 WSL。内存不足的机器需先关闭 Docker 等大内存进程。

## 二、WSL 内编译补丁版 QEMU

```bash
# 以 root 操作（或 sudo）
apt-get update && apt-get install -y build-essential ninja-build meson pkg-config \
  libglib2.0-dev libpixman-1-dev libgtk-3-dev libsdl2-dev libseccomp-dev \
  libfdt-dev python3 python3-venv clang lld dosfstools cpio gcc-aarch64-linux-gnu \
  zlib1g-dev libslirp0 git

# 下载 QEMU 11.1.2 源码（国内用 tuna 镜像）
wget https://mirrors.tuna.tsinghua.edu.cn/qemu/qemu-11.1.2.tar.xz
tar xf qemu-11.1.2.tar.xz

# 应用上游三个索尼补丁（在 fx30-qemu 克隆的 source/ 目录）
git clone https://github.com/chocotan/fx30-qemu /root/fx30/fx30-qemu
cd qemu-11.1.2
patch -p1 < /root/fx30/fx30-qemu/source/qemu-sony-native.patch
patch -p1 < /root/fx30/fx30-qemu/source/qemu-directory-sd.patch
patch -p1 < /root/fx30/fx30-qemu/source/qemu-sony-usb.patch
```

QEMU 11.x 需要三个 wrap 子项目（网络受限时手动放置到 subprojects/）：
`keycodemapdb`、`berkeley-softfloat-3`、`berkeley-testfloat-3`（revision 见 qemu 源内
`subprojects/*.wrap`），然后 `--wrap-mode=nodownload` 配置：

```bash
mkdir build-sony-ui && cd build-sony-ui
../configure --target-list=aarch64-softmmu --enable-gtk --enable-sdl \
  --enable-seccomp --enable-vvfat --disable-opengl --disable-docs --disable-tools \
  --wrap-mode=nodownload
ninja qemu-system-aarch64
# 产物放到克隆约定位置
mkdir -p /root/fx30/fx30-qemu/runtime/sources/qemu-11.1.2
cp -r "$(pwd)" /root/fx30/fx30-qemu/runtime/sources/qemu-11.1.2/build-sony-ui
```

参考脚本：本仓库 `qemu/build-qemu-wsl2.sh`。

## 三、固件导入

1. 获取索尼官方 **ILME-FX30 6.01** 更新包 `BODYDATA.DAT`（SHA256
   `33f287f322990b20796cafcd968d130fac04228f5b620b823f407b09a02428f9`），
   放到克隆的 `qemu/firmware/`（按上游 README 布局）
2. 在 **WSL 原生文件系统**里执行导入（不要用 /mnt/c 或 Windows 路径——权限和
   符号链接会损坏，导致 `Failed to execute /init (error -13)` 内核恐慌）：

```bash
cd /root/fx30/fx30-qemu/runtime/analysis
python3 fx30_import.py   # 解密+解包分区, 生成 menu-root/ 与 cpio
# 成功标志: FX30_PREPARED ... files=4349
```

## 四、安装本仓库的增强 kit

```bash
# 把本仓库 qemu/kit 拷进 WSL（Windows 路径 /mnt/e/... 按实际调整）
cp -r /mnt/e/ProgramProject/Builder/fx30-fw-search/qemu/kit /root/fx30-kit
cd /root/fx30-kit && bash install.sh /root/fx30/fx30-qemu
```

kit 内容：

| 文件 | 作用 |
|---|---|
| `overlay/tools/patch-appfw-rawmenu.py` | RAW 文件类型菜单补丁器（5 字节等长补丁） |
| `overlay/tools/stage-ui.py` | 打包器：新增 `FX30_RAW_MENU=1` 档案 + 连拍/RAW 链式组合 |
| `overlay/tools/run-ui.py` | 验收器：新增 `--raw-menu` / `--display` 参数 |
| `overlay/runtime/analysis/fx30_qemu.py` | 速度优化版（loglevel=3、去 initcall_debug、tb-size 1024） |
| `navdriver.py` | 交互式导航器：boot 一次，队列式按键驱动，bootseq 宏重放 |
| `keypad.py` | 终端键盘映射（方向键/回车/m/f/h/s/d/p/v/数字候选键） |
| `fx30-start.sh` | 一键启动脚本 |
| `ppm2png.py` | 纯 Python PPM→PNG 转换（无 PIL 依赖） |

## 五、编译 guest 注入件 + 打包

```bash
cd /root/fx30/fx30-qemu
bash tools/build-ui.sh          # 交叉编译 menu-observe/inject-key 等注入件
# 基线打包
python3 tools/stage-ui.py
# 或 RAW 菜单补丁
FX30_RAW_MENU=1 python3 tools/stage-ui.py
# 或连拍补丁
FX30_APPFW_BURST=1 python3 tools/stage-ui.py
# 或两者组合（链式应用, 字节不重叠）
FX30_APPFW_BURST=1 FX30_RAW_MENU=1 python3 tools/stage-ui.py
```

**注意**：若遇到 `Logical sector size is zero`，删掉残次的
`runtime/analysis/simulation/ui-card.fat` 重新运行（早期失败留下的全零文件
会导致 mkfs 被跳过）。

## 六、启动与操控

```bash
/root/fx30-start.sh           # 一条命令: 杀旧实例+清队列+启动+自检
# 另开一个终端:
sudo python3 /root/keypad.py
```

时间线：窗口秒出（初期黑屏正常）→ 约 3-5 分钟出现像素映射对话框
→ **直接按一次回车**（"取消"已默认高亮，千万别先按方向键把高亮移到 OK，
无传感器像素映射会永远卡住）→ `m` 开菜单 → 方向键导航。

keypad 键位：

| 键 | 功能 | 键 | 功能 |
|---|---|---|---|
| ↑↓←→ / waxe | 方向 | m | MENU（按下时触发 still 模式桥） |
| 回车 | ENTER 确定 | f | Fn |
| h / s | 半按/全按快门 | d | 截图存档 |
| p | 参数探针 → `/root/probe.txt` | v | EXPOSURE_MODE 候选 |
| 1-9 | RAW: 任意键码测试 | q | 退出 keypad |

每键自动截图到 `menu-runs/<run>/frame-*.ppm`，用 `python3 ../../ppm2png.py .` 转 PNG。

## 七、开机宏自动重放

把按键序列写入 `/root/bootseq.txt`（逗号分隔），每次启动 settle 后自动回放：

```bash
echo 'ENTER,MENU,LEFT,DOWN,RIGHT' > /root/bootseq.txt
```

## 八、已知限制与未尽事项（诚实清单）

1. **vpool_alloc 渲染停顿**：上游未解的已知问题，多轮菜单操作后可能黑屏卡死，
   只能重启。见上游 `docs/analysis/menu-vpool-wait.md`
2. **按键白名单**：guest 注入器 `fx30-input.c` 的 `key_mask()` 是硬编码白名单
   （nav 六键+FN+快门探针），其它键码递不进相机。MODE 键暂未可用——需要实现
   动态订阅表（钩住 SetEventKeyList 记录真实键表）后重编 guest 件
3. **模式切换**：stills 切换靠 `FX30_NATIVE_STILL` 桥（MENU 按下时调原厂
   `change_exposure_mode`），无 MODE 按钮界面
4. **参数不持久**：`backup.ko` 以 `Backup_save=0` 加载，重启全部重置。
   持久化路线已设计（`Backup_sync_all` + seed 替换），未实施
5. **无 CMOS**：取景永远黑色，不能真拍照验证出片——RAW 实际编码只能真机验收
6. TCG 软模拟慢：boot 3-5 分钟，按键响应 2-5 秒。`smp>1` 会更慢（已验证回滚）

## 九、真机部署警告

QEMU 验证只证明菜单链/取值链。**上真机前必读上游 WBI 警告**：任何固件修改后必须
清理 WBI（Warm Boot Image），否则相机从旧快照恢复等于没改。详见上游 README 与
`report/2026-11-04-fx30-device-burst/`。
