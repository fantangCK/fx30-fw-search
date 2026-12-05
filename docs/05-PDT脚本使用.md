# 05 · PDT 脚本使用

脚本：[`tools/pdt_lossless_raw.py`](../tools/pdt_lossless_raw.py)

原则：只写 PDT。固件分区不改。`appFw.so` 不改。`0x4003` FORMAT 和 `0x4006` FIRMUP 不使用。

## 1. 准备代码

```bash
git clone --recurse-submodules git@github.com:fantangCK/fx30-fw-search.git
cd fx30-fw-search
```

已有克隆时：

```bash
git submodule update --init --recursive
```

## 2. 准备依赖

脚本直接引用 `reference/Sony-PMCA-RE`。也可以显式指定 PMCA 路径：

```bash
python tools/pdt_lossless_raw.py --pmca /path/to/Sony-PMCA-RE env
```

最低运行依赖：

```bash
python -m pip install -r requirements.txt
```

Windows 上 libusb backend 缺失时，再安装：

```bash
python -m pip install libusb-package
```

Windows 侧仍按 `fx30-senser-map` 的要求处理驱动：

1. 安装 Zadig。
2. 给 `054C:0E0E` 安装 libusbK。
3. 给 `054C:0336` 安装 libusbK。
4. 相机 USB 模式设为海量存储器。

Linux/macOS 可以运行同一套脚本。权限问题按本机 udev 或系统 USB 配置处理。

## 3. 一键环境检测

```bash
python tools/check_env.py
```

检测项：

- Python 版本
- PMCA 源码是否存在
- PMCA 是否可导入
- pyusb 是否存在
- pycryptodome/pycryptodomex 是否存在
- libusb backend 是否可用
- 当前能否扫描到 Sony USB 设备

未接相机时，最后一项会显示 `no Sony device detected`。这不影响依赖判断。

也可以使用等价命令：

```bash
python tools/pdt_lossless_raw.py env
```

## 4. 只读检查

```bash
python tools/pdt_lossless_raw.py probe
```

脚本按顺序执行：

1. 查找 `054C:0336` 服务身份。
2. 找不到服务身份时，从 `054C:0E0E` MSC 身份开始认证。
3. 检查 HASP 长度。必须是 88 字节。
4. 读取固件版本。
5. 读取 live PDT。
6. 保存快照到 `dumps/`。
7. 打印 `0x913A4` 的活动值和 `0x913A4..0x913A7` 数组。

预期当前值：

```text
05050505
```

不是这个值时停止。先核对机型、版本和备份结构。

## 5. dry-run

```bash
python tools/pdt_lossless_raw.py write-lossless --dry-run
```

预期只出现一处变化：

```text
0x913A4: 0x05 -> 0x01
```

`0x913A4..0x913A7` 是 setting-array，不是重复副本。默认只写 index0。需要覆盖全部槽位时才加：

```bash
python tools/pdt_lossless_raw.py write-lossless --dry-run --all-slots
```

dry-run 不写相机。

## 6. 写入 lossless

```bash
python tools/pdt_lossless_raw.py write-lossless --yes
```

`--yes` 是显式确认。没有它，脚本不会写。

脚本流程：

1. 检查 HASP。
2. 检查 6.00 版本。
3. 读取完整 PDT。
4. 保存写前快照。
5. 修改 index0 目标字节。
6. 写回 PDT。
7. 执行 save。
8. 再读回验证。

写入成功后，手动冷启动：

1. 拔 USB。
2. 取电池。
3. 等待至少 30 秒。
4. 装回电池。
5. 开机。
6. 单张拍摄一张 RAW。

## 7. 检查 ARW

```bash
exiftool -RAWFileType -FileFormat -BitsPerSample -Compression image.ARW
```

重点看压缩格式。文件体积只作辅助判断。

## 8. 回滚 compressed

```bash
python tools/pdt_lossless_raw.py write-compressed --yes
```

该命令把 index0 目标字节恢复为 `05`。

## 9. 回滚完整快照

优先使用写前完整快照：

```bash
python tools/pdt_lossless_raw.py restore dumps/pdt_before_YYYYMMDD_HHMMSS.bin --dry-run
python tools/pdt_lossless_raw.py restore dumps/pdt_before_YYYYMMDD_HHMMSS.bin --yes
```

完整快照回滚比手写字节更可靠。先 dry-run。再实际写入。最后冷启动。

## 10. 输出约定

脚本状态分四类：

```text
[OK]    检查通过或操作完成
[STEP]  当前执行阶段
[WARN]  可继续但需要人工确认的状态
[FAIL]  中止原因
```

`FAIL` 出现后不要连续重试。先保存输出。再核对驱动、USB 模式、固件版本和快照。
