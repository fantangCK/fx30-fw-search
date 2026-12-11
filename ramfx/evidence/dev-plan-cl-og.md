# CL 滤镜 + OG/超采 开发计划（2026-12-11 侦察后修订）

## 颠覆性发现：上游 Pilot 已实现 a6700 版全部三种视频模式

`pilot/upstream/modules/video_modes/`（Himpq/Pilot，a6700 fw2.00 真机验证）：

| 模式 | a6700 实现 | 对应用户需求 |
|---|---|---|
| 2K OpenGate | HD 24-60p 档输出 1920×1280 3:2 | （附赠） |
| 6K 420 | XAVC HS 4K 档输出 5760×3240 | — |
| **1080p (6K OS)** | HD 档 5952×3348 全读出超采 | **1080 超采** ✓ |
| **4K OpenGate** | 3840×2560 | **4K OG** ✓ |
| **5.76K OpenGate** | 5760×3840 | **"全分辨率 OG"最接近的已验证形态** ✓ |

注意：6192×4128 全传感器录像在任何项目里都未实现（连续读出未证明）。
上游 models.json 已注册 fx30 目标；`targets/fx30/`（ap hook + cp/uipc_v4 hook）已存在。
**任务性质 = 把 a6700 video_modes 移植到 FX30 6.01**，不是从零发明。

## Pilot CP 访问架构（与 wildcard 完全不同）

- Pilot 在 CP 固件里注入 patch handler（`targets/fx30/cp/uipc_v4/hook.S` + `patch_handler.c`），
  挂钩 UIPC 消息处理，AP 发 0x7E 批帧 → CP 侧自己执行带旧值校验+读回验证的写入
- FX30 CP 内存地图已验证：EXEC 0x128000-0x1134000 / DATA 0x1136000-0x167CE74
- 状态回执槽 0xB79A20；cp_mem API 对模块透明
- 对比：wildcard 用 sen_dma AP 侧直读直写。**两条路都要求 CP 在运行**

## QEMU 的硬边界（已实证）

- 上游 fx30-qemu 文档明确：raw CP 不在当前 QEMU 执行；CMOS→encode→MPR/Fsys 链未连通
- cp-probe 9 轮测试：两次扫完 52MB 全零可读，七次在 0x1c0000 后停更（疑挂起或日志丢失）
  → sen_dma 在 QEMU 不通，与文档一致。**停止在 QEMU 迭代 cp-probe**
- QEMU 能验收的：菜单 UI、AP 侧补丁机制、只读状态路径（"CP unreadable" 显示）
- **一切 CP 效果（CL 色彩、OG 录像、超采）只能真机验收**

## FX30 已验证资产汇总

1. fx30-open-gate-test kit v2：**4K OG 已在真机录制成功**（3840×2560, XAVC S 24p/25p）
   - 传感器寄存器矩阵 0x1038d1c（154 行，cpapp-b.bin 内）
   - 窗口 5952×3968 从 row 94；record/packer 结构同 A7 IV
   - XAVC HS 4:2:2 有起录重启问题（未解）
   - 5.7K (5760×3840) 已构建未上机
2. pilot/modules/opengate：输出表 CP VA 0x155d43c（DATA 区内）只读探针已写好
3. pilot/modules/oversample：1080 超采方向的手工补丁（CP EXEC 区代码补丁 0xa7c2b8/0x46bd9c），实验性
4. CL：矩阵表运行时形态已从 QEMU 内存扫到（工具 ramfx/scan-cp-matrices.py 两分钟可复现）

## 开发顺序（修订）

### OG/超采线（优先级高——a6700 版已存在，移植是机械工作为主）

1. **V1: FX30 DRVREC 静态分析**（离线，纯静态）
   - 在 cpapp-b.bin 明文区定位 DRVREC 记录阵列（对照 a6700 表结构：
     记录间距/索引 10/11 = HD 档，几何字段 5952×3348 等）
   - 建立 文件偏移 ↔ CP VA 映射（DATA 区基址 0x1136000 锚定）
   - 产出：FX30 stock DRVREC 转储 + 对照表
2. **V2: 4K OG 表移植**（离线）
   - 以 fx30-open-gate-test 的真机验证数据为基准（它已解决传感器窗口/输出表）
   - 生成 video_modes 格式的 FX30 4K OG 表（va/len/stock/patch 四元组）
3. **V3: 1080 超采 + 5.76K 表**（离线，参考 a6700 cp_1080p_os_tables.h 语义）
4. **V4: 模块适配** — video_mode_patches.c 的 AP/AVCAM 侧地址换 FX30 值
   （FX30 av-cam 与 FX3 同构，og-kit 有偏移映射）
5. **V5: 真机验证**（用户参与，USB RAM-only kit 方式，遵守 reference/fx30-open-gate-test/AGENTS.md 红线）

### CL 滤镜线

1. **C1: 运行时复合引擎离线验证**（纯 PC 可测）
   - wildcard T 配方 + 已提取的 FX30 矩阵数据 → 宿主侧复合正确性测试
2. **C2: CP 写通道抉择**：Pilot cp_mem（需 CP patch handler 部署）vs sen_dma（wildcard 式）
   —— 取决于真机部署形态，与 OG 线共用基础设施，建议走 Pilot cp_mem
3. **C3: 描述符/pmap 逆向**（需要真机 CP 内存 dump，CP VA 直读）
4. **C4: 菜单接入**（原厂颜色/色调页，QEMU 可验 UI）

### 共同前提

- 真机测试纪律：RAM-only、电池拔出即复原、先只读 dump 再写入、旧值校验
- QEMU 仅用于菜单与 AP 侧逻辑回归

## V1 进展（2026-12-11 本轮实测）

### 已证实：文件偏移 = CP VA（静态映像区）

cpapp-b.bin 明文区内的指针（如 0xba9160、0x8238af）直接以自身文件偏移为值，
且解析到有效结构（命令表/派发表，代码指针落在 EXEC 区 0x128000-0x1134000 内）。
**静态表：file offset == CP VA**。DATA 区（0x1136000+）是运行时才存在的 RAM。

### 输出尺寸模板表已定位：cpapp-b.bin 0xb5c8c0 起

- 记录 stride 0x2c，字节 8-11 是 u16le 尺寸对（`00 0f 70 08` = 3840×2160）
- 与 pilot opengate 探针的运行时输出表字节格式完全吻合
  （运行时副本在 CP DATA VA 0x155d43c —— 静态模板→运行时拷贝的关系）
- byte16 是模式索引（01/03/04），记录内含三个子表指针（如 0xba9160 命令表、
  0xbaa960 参数表、0xbac160 派发表）
- `00 10 70 08` 变体 = 4096×2160（FX30 的 DCI 4K 档）
- 尺寸值 0x5a0=1440 / 0x4ec=1260 / 0xb4=180 / 0x21c=540 等待解

### 下一步（V1 收尾）

1. 完整转储 0xb5c8c0 表区，按 byte16 索引归类，建立模式索引→输出几何对照
2. 对照 fx30-open-gate-test 的真机验证值（5952×3968 row94、输出表 og bytes），
   定位需要改写的精确记录
3. 找 DRVREC 主阵列（a6700 idx10/11 对应物）：搜 5952/3348 (0x1740/0xd14) 密集区

## V2 进展（2026-12-11 第二轮）

### 坐标系破案（关键）

- fx30-open-gate-test kit 的地址 = **真机 CP VA**（真机验证过的坐标系）
- QEMU workspace 的 cpapp-b.bin（fc4cda0e）是**重打包版**，明文区整体下移 0x108000；
  原始 cpapp-b.bin（2877ba56，即 kit 的 artifact_sha256）才是相机真身
- kit 9 个静态补丁点在 QEMU 副本的 -0x108000 处全部 64 字节前缀+全长匹配 ——
  设计数据本身验证无误
- 推论：早前"文件偏移=CP VA"的证明在**各自坐标系内**都成立；真机工作一律用 kit 坐标

### 已交付：pilot/modules/videomodes/

- `gen_fx30_og_tables.py`：把 kit 真机验证设计（ogsq_fx30_v2 + outsz2560）转成
  Pilot 风格 {va,len,stock,patch} 四元组 C 头文件，自带 stock 字节校验
- `fx30_og_tables.h`：**4K OG CP 侧核心补丁表**（10 项）：
  两个 3000 字节 picture record + geometry/crop/stream0/stream1/LC/readout/寄存器矩阵
  + 输出尺寸 3840×2160→3840×2560（0x155d444）
- rc=0 全部校验通过。这是 FX30 4K OG 的传感器+输出侧完整 CP 数据载荷

### 完整模式还缺（按依赖序）

1. stored drive-parameter records 运行时层（指针链定位 + per-mode 0x160 字节记录，
   kit 有 NTSC/PAL 双变体数据在 design JSON stored_records 里，未生成）
2. AP 侧编码器补丁（ogfile2560_hs_s_fx30_v2，107 点，av-cam 内存，memory_patch 路径）
3. lcd32dsq 屏幕布局（CP RAM 站点）
4. Pilot 模块本体：verify-before-write + 模式状态机 + 菜单
5. 1080 超采 / 5.76K：同样流程，数据在 cp_1080p_os_tables.h(a6700)语义 + og57n/og57cp 设计
