# QEMU 菜单补丁测试日志（连拍对照 + RAW 狩猎）

## 测试协议（用户制定）

**一次只测一个变量**，每种测试完成后暂停由用户人工检查，确认再测下一种。
已验证的补丁可作为后续测试的基础设施（不算变量混杂）。

## 对照测试 1：纯连拍补丁 —— ✅ 通过

运行 `menu-runs/burstctl233101`（settle 60s，18 键用户序列原样重放）：

```
ENTER,MENU,LEFT,DOWN,RIGHT,LEFT,DOWN,DOWN,DOWN,DOWN,RIGHT,ENTER,DOWN,RIGHT,RIGHT,ENTER,MENU,MENU,ENTER
```

**帧证据**：
- frame-012：驱动模式选择器中 **HI+ 连拍项可见**（原厂 FX30 无此项）
- frame-013/014：连拍速度子档 Hi+/Hi/Mid/Lo 可选、高亮正常移动
- frame-016：`撮影 > ドライブモード`（8/56页）驱动模式值 = **連続撮影**（已选中生效）

**补丁纯净性**：staged appFw sha256 `ab0333be...`（独立于 pristine/combo/rawmenu 哈希），
rawmenu 审计 enabled:False。

**附带验证**：`FX30_NATIVE_STILL` 桥确实工作——MENU 键（0x1ab）按下即触发
`fx30_drive_mode_request_still()`，经原厂 `change_exposure_mode` 切入静态影像模式。
机制详见 `guest/ui/fx30-drive-mode.c`：钩住 change_exposure_mode/boot_start_seq 入口，
捕获真实 model receiver，重放原装参数（dial≤4 保留 P/A/S/M，否则 M 档）。

## 14bit / 无损压缩调查结论（静态分析）

- **该菜单不是位深开关**（上游审计原话），位深由成像管线决定，UI 无 14/12bit 选项
- 叶行产品标志：纯 Lossless Comp(value 1) 标志 `000000001` 几乎全系列隐藏（仅 c8 一款机身可见）；
  L/M/S 分辨率变体 `101101000` 属高像素机身群——**纯无损压缩是索尼最新机身独占特性，藏得最深**
- 真机规律：无损压缩恒 14bit，无有损压缩连拍掉 12bit 的问题；但 FX30 电影机管线是否有
  14bit 静态影像无损编码路径是开放问题——**菜单可见 ≠ 能出片**
- 运行时另有逐值 validity 回调（如 `0x1e31230`）独立于可见性，可能灰显——补丁器 deferred 项

## RAW 狩猎（进行中，未决）

- 运行 `rawhunt000028`（组合补丁 burst+RAW，16 键重放后手动接管）：
  用户手动导航到达 `撮影 > 画質/記録`（3/56页），可见行：JPEG/HEIF切換、
  画質/画像サイズ設定(1: RAW 26M)、アスペクト比、記録方式、動画設定、高感度ノイズ低減、HLG静止画。
  **该页上半部分未见独立 RAWファイル形式 行**；页面底部有滚动箭头（下方还有行），
  且已进入画質/画像サイズ設定子菜单探查——会话在用户休息前未有定论
- 已知盲区：RAW File Type 有三个槽位参数 `0x387/0x38d/0x393`（同名、回调不同），
  当前补丁只翻了 `0x387` 父项可见性——若菜单实际挂载其他槽位则不可见，阴性结果需扩槽重测

## 启动脚本演进

## 启动脚本序列（2026-12-09 修正定稿，必须保留）

三个启动脚本变体（文件名区分，不是命令行参数），install.sh 全部部署到 /root/：

| 脚本 | 序列 | 用途 |
|---|---|---|
| `fx30-start-rawtest.sh` | `ENTER,MENU,LEFT,DOWN,RIGHT,DOWN,ENTER,ENTER,UP,UP,ENTER,DOWN,DOWN,ENTER`（**14 键**） | RAW 测试：落点=RAW 质量选择器（compressed 出厂选中态） |
| `fx30-start-shoot.sh` | `ENTER,MENU,LEFT,DOWN,RIGHT,LEFT,DOWN,DOWN,DOWN,DOWN,RIGHT,ENTER,DOWN,RIGHT,RIGHT,ENTER,MENU,MENU,ENTER`（连拍楔形序列） | 连拍/静态影像模式楔入 |
| `fx30-start.sh` | 同 rawtest（默认=主线） | 默认启动 |

**rawtest 14 键逐键分解**：ENTER(取消像素映射) MENU(开菜单) LEFT(侧边栏)
DOWN(撮影大类) RIGHT(进页面) DOWN(行下移) ENTER(进画質/画像サイズ設定)
ENTER(开ファイル形式选择器) UP,UP(移到RAW) ENTER(确认RAW格式→RAW記録方式行动态出现)
DOWN,DOWN(光标到RAW記録方式行) ENTER(打开RAW质量选择器)。

**修正记录**：旧版为 15 键（尾部 DOWN,DOWN,DOWN,ENTER），用户实测确认
**DOWN×2+ENTER 即到达**（13=DOWN 14=ENTER），多按的一个 DOWN 会错位，已修正。

旧文档原文：

```
ENTER,MENU,LEFT,DOWN,RIGHT,DOWN,ENTER,ENTER,UP,UP,ENTER,DOWN,DOWN,DOWN,ENTER
```

用户根据手动探索的菜单布局设计，开机自动下探到 RAW 设置疑似位置，便于直接观察。
（早前精简版 ENTER,MENU,LEFT,DOWN 已被此扩展版取代）

## 操作偏好记录

- 定时监控截图节奏：**1 帧/分钟**（不要高频转储）
- `fx30-start.sh` 会先杀旧实例——手动双击会误杀正在运行的会话（rawhunt 即因此被中断过一次）

## 下次会话续做点

1. 用固化 15 键序列重启，验证落点是否停在 RAW 疑似位置（rawauto003402 关机前未完成重放）
2. 若落点正确但无 RAW File Type 行 → 扩补丁到 0x38d/0x393 槽位父项+叶行重测
3. 若行存在但灰显 → 定位 runtime validity 字节
4. 若行存在且可选 → QEMU 侧菜单链验收通过，进入真机验证讨论
