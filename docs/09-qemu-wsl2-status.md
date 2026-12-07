# FX30 QEMU WSL2 运行状态与交接 (2026-12-07)

## 当前状态：RAW 菜单验证进行到「菜单渲染」环节，卡在 vpool 停顿

### 已打通的链路（全部验证过）
1. WSL2 Ubuntu 24.04 + QEMU 11.1.2（3 个 Sony 补丁）编译完成，GTK/SDL 显示经 WSLg 直出 Windows 桌面
2. 固件导入在 WSL 原生文件系统重做（权限/符号链接正确），`ui.cpio` 743,636,480 B
3. guest 注入件全部用上游 `build-ui.sh` 在 WSL 重编（Windows 交叉编译的 `.interp` 嵌了 `E:/...` 路径导致 `system-sound-owner: not found`——已修复）
4. **启动链完整**：kernel → 模块 → `FULL_SOUND_OWNER_READY` → bootin.elf → im.elf → AP → 原厂 UI 渲染
   - 关键：上游 `run-ui.py` 的 extra_cmdline 带 `memrsv=0x00020000@0x41d000000:uc fullsystem.sound-owner=1` 等声效/引控内存保留，缺了会 `FULL_SOUND_OWNER_FAILED` 且 session.sh `exit 1` 永远起不了 AP
5. **像素映射对话框**（首屏）→ ENTER 取消 → **拍摄页**（movie 模式 HD 50p）→ MENU → **菜单成功打开并渲染**（rawmenu1 运行，截图在 `qemu/workspace/rawmenu1/after-01.png`）
6. 按键注入 `consumed_rc 0` 全部正常
7. `FX30_RAW_MENU=1` staging 验证通过：5 字节补丁（support 表 `0x37e0894` + 父可见性 `0x43f687a` + 叶行 uncompressed `0x43db05a` / lossless `0x43db0f2` / compressed `0x43db352`），派生 appFw.so sha `af291635…`，ui-assets.json 的 `appfw_rawmenu.enabled=true`

### 修改过的上游文件（勿回滚）
- `tools/stage-ui.py`：FX30_RAW_MENU 支持 + manifest 写 `appfw_rawmenu` + guest_files appFw.so 条件（本次补齐）
- `tools/run-ui.py`：新增 `--raw-menu` 与 `--display` 参数（补丁脚本在 `qemu/workspace/patch_runui.py`）
- `tools/patch-appfw-rawmenu.py`：RAW 菜单补丁器
- `.sh/.py` 全部转过 LF（Windows 检出的 CRLF 会破坏 bash）
- 后台驻留/交互工具：`runtime/analysis/navdriver.py`（见下）、`runtime/analysis/ppm2png.py`（纯 python PPM→PNG，因 PIL 未装且 fx30_qemu.ppm_to_png 静默失败）

### navdriver 交互导航器用法
```
cd /root/fx30/fx30-qemu/runtime/analysis
python3 navdriver.py menu-runs/navX --seconds 130     # 前台跑（WSL 会话杀掉会连坐，用 exec 后台壳）
echo 'SEQ:ENTER,MENU' > /tmp/navcmd                   # 批量按键
echo 'MENU' > /tmp/navcmd ; echo 'DUMP' > /tmp/navcmd ; echo 'QUIT' > /tmp/navcmd
```
每键自动 screendump 到 frame-NNN.ppm，用 `python3 ../../ppm2png.py .` 转 PNG 后拷 /mnt/e 查看。

### 当前卡点：菜单打开后黑屏（vpool 停顿）
- nav1 运行：ENTER 取消像素映射 ✓ → MENU 后屏幕全黑，再按 MENU 仍黑
- console.log 证据：`FRAME_DRAW` 只跑到 call=8 后停滞；`RCV_MSG_WAIT tid=320 timeout=0`（AppFw 不定等）
- **这是上游记录在案的 `vpool_alloc` 不稳定**（docs/analysis/menu-vpool-wait.md），不是 RAW 补丁引入——rawmenu1 在 movie 模式下菜单完整渲染过
- 疑似诱因：`FX30_NATIVE_STILL=1` 桥（stage-ui.py 无条件注入）在 MENU 按下前后触发 movie→still 模式切换，切换黑屏期间渲染管线卡死。上游连拍验收也栽在「多轮操作 vpool_alloc 等待」
- **下次排查方向**：
  1. 读上游 `docs/analysis/menu-vpool-wait.md` 的精确采样点
  2. 试验 A：stitch 掉 FX30_NATIVE_STILL（改 stage-ui.py 条件化）在纯 movie 模式验证菜单稳定性——但 RAW File Type 是 still 专属菜单，终究需要 still
  3. 试验 B：拉长 settle 到 200s+ 让模式切换在按键前完成；rawmenu1 的 150s 在 movie 模式够，still 切换可能更慢
  4. 试验 C：用 menu-readmem 读 BSS 门控字节验证 5 字节补丁是否生效（不依赖视觉）——parent/leaf visibility 是静态表，菜单构建时已被消费，getter/validity 才是运行时。菜单即便卡渲染，内存里的 GUI model store 可能已有项目记录
  5. 对照上游 `report/2026-11-03-fx30-native-burst-menu/` 的验收环境差异

### 关键路径速查
- WSL 工作区 `/root/fx30/fx30-qemu`；QEMU 二进制 `runtime/sources/qemu-11.1.2/build-sony-ui/qemu-system-aarch64`
- 固件/staging：`runtime/analysis/ui.cpio`、`ui-assets.json`；菜单 rootfs `runtime/analysis/menu-root`
- 截图归档：`qemu/workspace/rawmenu1/`（Windows 侧 E:\ProgramProject\Builder\fx30-fw-search\qemu\workspace）
- RAW File Type 菜单位置（Sony 树形菜单）：撮影（相机图标）→ 画質/記録 → RAWファイルタイプ；属 still 专属
- 上游连拍导航序列参考：ENTER MENU LEFT DOWN RIGHT LEFT DOWN×4 RIGHT ENTER DOWN ENTER MENU（见 report/2026-11-03 appfw-selection.md）
- 上游菜单是瓦片式メイン仪表盘 + 侧栏分类图标；RAW 在树形菜单深层，不在瓦片页

### 环境注意
- `.wslconfig` 已配 27GB（`-m 24576` 需要）；内存不足先关 Docker
- WSL 里 `ps aux | grep qemu-system | wc -l` 验证 QEMU 存活（pgrep 有 15 字符限制）
- wsl bash -c 里 `$VAR` 会被外层吞掉——用全路径不要用变量
- `pkill -f qemu` 会误杀自己（命令行含同样字符串）

## 追加 (会话2): 队列输入 + 探针 + 持久化分析
- navdriver 改为队列式: 生产者写 /tmp/navq/<ns时间戳> 文件, 驱动按序消费; keypad.py 同上 (time.time_ns 命名)
- keypad 键位: 方向/回车/m=MENU/f=FN/h,s=快门/d=截图/p=PROBE探针/q退出; PROBE 输出 /root/probe.txt (产品列/still模式证据/线程状态)
- 模式切换: FX30 是 MODE 按钮非转盘; EXPOSURE_MODE(0x71c7) 疑似即 MODE 键, 待实测确认; 自动桥 FX30_NATIVE_STILL 钩在 MENU 按下时调原 change_exposure_mode(w1..w5 含 switch/dial position)
- 参数持久化: seed=/setting/Backup.bin (backup.ko Backup_load=1 灌入); backup-dump 按 ID 读 (Backup_read ABI), 全量快照需逆向 Backup.bin 布局或直读 /dev/mem 备份区; Backup_save=0 是上游故意; 中间方案=SEQ宏开机重放
- 速度优化结果: loglevel=3+去initcall_debug+tb-size 保留(无害); smp=4 已回滚为 1——MTTCG 拖垮串口往返致输入超时, 教训: 一次只改一个变量
- 守护化: setsid nohup ... </dev/null 防会话回收; pkill 用 'navdriv[e]r' 括号 trick 防自杀(且命令行内不得再出现裸 navdriver 字样)
- 遗留: nav8+ 串口在 OBS 洪水下注入超时仍需根治(砍日志或换注入通道); vpool 黑屏未解

## 追加 (会话2末): Backup_sync_all 持久化突破 + MODE 键排查状态
- **Backup_sync_all** (ma1co 权威): 相机 boot 时 Backup.bin 拷入内存, 运行期 Backup_read/write 全在内存副本; 调 Backup_sync_all 写回文件. 持久化链路: guest 调 sync → /setting/Backup.bin 更新 → base64 串口传出 → 替换 seed-setting/Backup.bin → 下轮启动恢复. backup-dump 同库大概率有此符号, 需写 backup-sync.c 小工具
- Backup.bin = 2,253,564B, BK4\0 magic 头
- MODE 键排查: 0x71c7(EXPOSURE_MODE) 排除; 候选 0x1ad/1ae/1b0/1d1/1d6/1f5/1f9/13/4b 全排除
- 订阅表 0x2f99440 (1086×12B {id,key,cond}): 第二列含 0x70xx 段 64 个码 (FN=0x7095 在内) + 0x1a5/1ad/1d1/1d6/1f1/1f4/1f5/1f9/0x3e8; 注意 nav 六键 (1ab/1ac/3/30/15/1af) 不在此表 — 另有 nav_keys 注册
- 下一轮: 自动扫描器 (批量注入+屏幕diff) 代替人肉试键; 同时注意 KEY_RECV 日志可确认注入到达
- 社区老键码表 (ScalarInput 十进制 103/514 等) 属旧架构, FX30 不适用
- fx30-start.sh 启动脚本就位 (/root/), Windows 侧 qemu/fx30-start.bat

## 追加: 注入白名单真相 (重要教训)
- fx30-input.c key_mask() 硬编码白名单: nav六键+0x7095+0x71c7(门控)+0xa7/0x1f1(门控), 其它键码 return 0 直接丢弃 — 任意键码扫描在修桥之前无意义
- 正确修法: SetEventKeyList 钩子已存在, 在钩子里记录每组注册的实际订阅键列表(fx30_key_list 12B 结构), key_mask 改动态查表; 重建链: build-ui.sh → stage-ui.py → 重启
- 教训: 试验前先审注入链白名单/门控, 别让用户做不可能成功的操作
- settle 默认改 10s (fx30-start.sh 2:-10)
