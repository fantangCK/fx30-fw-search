# CL-1 FX30 cpapp-b.bin 槽位地图 — 逆向日志（进行中）

红线：未画完本图前不写任何 CP。目标产物：描述符表、U0D/Lmat 矩阵区、U01/Chroma 区、
gamma 曲线区、pmap、空闲 cave、EC_Ref 钩挂分布，以及 CP VA↔文件偏移映射。

## wildcard（a6700）架构参照系

源：reference/wildcard/src/a6700_looks_pack_ram.c、a6700_looks_compact_spec.h、a6700_fl23_spec.h、
docs/CREATIVE_LOOKS.md。

- 切包改写三类 CP 数据：gamma 曲线（每 look 一条影调曲线）、U0D 矩阵（3×16 网格 3×3 Q10/Q14，
  按 ISO 3 档 × 色温 16 档索引）、U01 chroma（8 通道饱和度表），外加描述符/pmap/模式表重定向。
- 描述符 28 字节：6×u32 表指针 + 1×u32 参数指针。a6700 stock 指针落在 CP VA `0x00de0000` 段
  （如 `0x00de5d5c`），payload 指针落在 gamma cave `0x0010xxxx`。
- a6700 关键 CP VA（仅供形状参考，FX30 无一可用）：U01 pmap 0x016F2294、U0D pmap 0x016F372A、
  U01 slots 0x016F2864、U0D slots 22..28 = 0x016F7974（stride 768B）、gamma cave 0x0010B000、
  描述符群 0x010d86xx..0x010d8bxx。
- 安全切换顺序：先恢复 stock→清 aux 描述符→写 cave/槽位→最后翻描述符/pmap→读回校验。
  全程零 PP 槽（desc 20..36 有 EC_Ref 高光钳制 546/576 of 1023）。NT/SE 保持原厂。
- 写入通道：ARM 用户态 mmap 物理内存（MAP_SHARED），RAM_LO 0x400000000。FX30 需自行验证。
- 矩阵按传感器校准复合 M = T·M_stock，wildcard 载荷是 a6700 校准，FX30 必须提取自己的
  stock 矩阵重复合（用户已决策）。生成脚本在 reference/wildcard（specs/gen_*.py 产物可参考格式）。

## FX30 cpapp-b.bin 文件侦察（2026-12-10）

文件：qemu/workspace/fx30-qemu/runtime/analysis/menu-root/cp/cpapp-b.bin
大小 17,220,776 B（0x106c4a8）。SHA-256 2877ba56…（stock，start.sh 每轮校验）。

- 0x0：ARM32 小 boot（低熵 0.58），首指令 e59f1004/e2811004 —— 经典 ARM 32 位 little-endian。
  CP 不是 AArch64。
- 0x10000：零带。0x20000..0xa90000：熵 ~7.0，代码+压缩数据混合主体。
- **0xa90000..0xec0000：熵跌至 1..6 —— 数据表区**（gamma/矩阵/查找表特征区，重点战场）。
- 0xec0000 附近近零 + 0xee0000..0xf10000 全零 —— 候选 cave/未用空间。
- 0xf20000..0x1020000：混合熵 1.7..6.8 又一组数据区。0x1030000..尾全零。

## 第一次表扫描（粗糙，仅方向性）

- gamma 形（单调 u32 升至高原）在 0xb4xxxx..0xb7xxxx 密集出现周期簇：0xb44000 段有 len≈103-130、
  步距约 0x5e8/0x618 的重复表列 —— 像按槽排列的曲线族；0xb6dde0 段有 0x8460/0xc02c/0xdc04
  高原值序列，相邻曲线高原不同 —— 像多档影调曲线。需按真实步距/对齐重扫，排除滑动窗口重叠噪声。
- Q10 矩阵形（对角≈1024、小非对角 i16 三乘三）在 0xb1/0xb3/0xb7 段有命中但可信度低；
  0xb175a0 是单位矩阵（1024,0,0/0,1024,0/0,0,1024）——中性校准参考点候选。
- 下一步不是继续猜表，而是**先找描述符**：28 字节记录内含 6+1 个同段 u32 指针、
  成片出现、指针反查应落在上述曲线/矩阵区。描述符密度和指向关系能一次性确认
  三张表的真实位置与 CP VA 段。

## 待办（按序）

1. 确定 cpapp-b.bin 的加载基址/VA 映射：boot 代码重定位逻辑 + QEMU 运行时内存对照
   （/root/fx30 下 QEMU 进程的物理布局、uipc 共享区）。产出 file_off ↔ CP VA 公式。
2. 描述符扫描：在数据区找 28 字节周期记录（6 个相近 u32 + 1 个远端 u32），聚类建表；
   与 stock 创意风格槽（ST/PT/VV/VV2/FL/IN/SH/BW/NT/SE = 10 槽）对应。
3. EC_Ref 钩挂：反汇编 CP 代码找高光钳制常量（a6700 为 65536/122880、546/576 of 1023）
   与描述符索引的引用关系，标出 FX30 的 PP 等效禁区。
4. U0D 3×16 网格确认：stock 矩阵提取点（CL-3 重复合的原料）。
5. pmap/模式表定位、gamma cave 候选（0xec/0xee 零带或 0x1030000 尾部）。
6. FX30 特性核查：电影机管线（S-Cinetone/S-Log3/Cine EI）是否复用同一描述符架构，
   视频描述符与拍照描述符是否分列（wildcard 两者分patch）。

## wildcard 写入通道细节（CL-2 直接参照）

作者**不是**直接 mmap CP 内存，而是用索尼自己的 DMA 弹跳引擎：

1. 从 libsencore.so 运行时绑定 `dmm_alloc`（分配 4KB 物理连续 DMA 弹跳缓冲）和
   `sen_dma(dir, src, dst, len)`（ARM 物理内存 ↔ CP 地址空间的搬运服务）。
2. 读：弹跳缓冲先填 0xEE 毒丸 → sen_dma(CP→ARM) → 读。写：先读回（read-modify-write 保对齐）→
   改字节 → sen_dma(ARM→CP) → 再读回 mem_eq 校验。64 字节对齐、2048 字节分块、
   CP VA 限定 [OG_CP_LO, OG_CP_HI]。全程零 mprotect、零代码补丁。
3. 信任前提：libsencore/libJiritsu SHA-256 + 3 个 CP 代码页哈希全部匹配才启用（与 RAMFX
   preimage 同款 fail-safe）。
4. 加载纪律：dlopen 后立即 unlink tmpfs 里的 .so（只存在于内存）；导出符号
   a6700_apply_look_pack 供菜单模块 dlsym(NULL) 松耦合调用；进菜单时做 1 页 live CP 检查，
   检测 warm-sleep 半重置并自动愈合。
5. **FX30 已确认 qemu/firmware/rootfs/usr/lib/ 同时存在 libsencore.so 与 libJiritsu.so** ——
   DMA 通道可行性推到 CL-2 验证符号与语义。

## ★ 2026-12-11 guest RAM 扫描突破（run ramfx-native-20261211-020644-URz7）

**矩阵表已在运行时内存找到并确认格式**。方法可分钟级复现：

- 工具（已入库）：`ramfx/scan-cp-matrices.py`（流式扫 /proc/qemu/mem，26GB 约 2 分钟）、
  `ramfx/verify-cp-matrices.py`、`qemu/workspace/analyze-grid.py`、`qemu/workspace/probe12.py`
- WSL 需 `apt-get install python3-numpy`（已装）
- 检测特征：连续 i16 按 stride-9 成 3×3 格，行和≈1024（Q10 white-preserving）、
  对角 500-1700、负非对角 —— 真矩阵无误

本轮命中（地址仅当次启动有效）：region 0x7516f7e00000 内字节偏移 0x4fa8217a8 等处，
两个大 region 内有重复副本（间距约 0x2484c0，疑似按管线/模式复制的多份表）。
样本（色温轴平滑演变）：
```
cell0: 1141 -205   88 / -52 1229 -154 /  70 -225 1179
cell1: 1078 -154  100 /  15 1214 -205 / -69 -236 1328
cell2: 1303 -205  -74 /  -9 1187 -154 /   7  -40 1057
```
**关键发现：表非连续**——12 格后出现全零空洞（cell12/13=0，cell14 有效，15/16=0，
cell17+ 又有效）。不是紧凑 3×16 网格直排；槽位/pmap 间接寻址才是真结构，
不能靠 contiguity 假设，必须逆向描述符（与 wildcard 文档一致：pmap 是稀疏 14 字节映射）。

- a6700 stock 哈希对比：在命中点按 stride768/slots{0,2,4,6,8} 朴素布局**未命中**——
  布局不同或校准不同，暂不可分；需先解出 FX30 真实槽位布局才有意义
- 提取物：WSL `/root/cp-scan/`（hits.txt、grid-main.bin 280B=12格+尾）
- QEMU 实例 URz7 本轮仍在跑，可继续动态分析

### 下一步（更新）
1. 用命中点反查静态：矩阵字节 pattern 在 cpapp-b.bin 明文区是否出现（若出现 →
   文件偏移↔RAM 偏移映射立刻可算，整个 VA 映射打通）
2. 分析空洞规律：dump 命中点前后 64KB 全部格位，画 occupancy 图
3. 找描述符：28B 记录指向这些矩阵区的指针表（CP VA 形式待解——
   先弄清 CP VA 与 ARM 物理/guest 内存的对应）
4. 重复命中点间距 0x2484c0 的副本语义（拍照/视频分管线？）

## 2026-12-11 反查结果（负结果，重要）

矩阵字节 pattern（8 格真值）在以下位置**全部无命中**：
- cpapp-b.bin 全区（LE/BE/u32/float32/stride12-36 各种编码假设）
- cp/ 目录全部文件（cpImg.dat、OldAmtCL.bin、DGU、DmmCfg、MIS 等）
- gzip/zstd/lz4/xz 压缩流假设——gzip magic 5 处全为随机假阳性，解压全失败

结论：stock 矩阵不以明文存在于固件文件。两种可能：
(a) cpapp-b.bin 高熵段是索尼私有/LZSS 系压缩，矩阵在压缩包内；
(b) 矩阵是 boot 时由更基础的校准原语**运行时计算生成**的（讽刺的是这正是
wildcard 的做法——索尼可能自己也是这么干的）。

**这不阻塞项目**：wildcard 架构本来就从 live RAM 读 stock 矩阵再复合，
读取问题已被 RAM 扫描解决（分钟级可复现）。受影响的只是静态 VA 地图捷径。

修正后的下一步：
1. **gamma 曲线做 file↔RAM 桥梁**（新关键路径）：gamma 表在 cpapp-b.bin 明文区
   （0xb4xxxx 周期簇）确实存在。在 RAM 里找同样的曲线 → 建立文件偏移↔内存偏移
   映射 → 压缩段之外的所有明文表全部可定位，描述符表大概率也在其中
2. RAM 里矩阵副本间距 0x2484c0 的语义（拍照/视频管线？）
3. 空洞 occupancy 图 → 理解 pmap 稀疏布局
4. 若需解压缩段：逆向 cpapp boot 代码（ARM32，文件头即是）找解压例程

---

## gamma 桥梁突破（2026-12-11，run ramfx-native-20261211-093347-5a1M 活体）

**文件↔RAM 映射已建立**：cpapp-b.bin 明文表区在 guest RAM 连续加载，多探针交叉验证。

### 验证事实

- 8 探针扫 24GB（numpy u64 预筛 + 64B 精确确认，约 3 分钟）：
  文件 `0xb1b400/0xce2800/0xce6400/0xcea000/0xd00000` 五探针 delta 完全一致
- **明文连续区边界：文件 0xa90000 ~ 0xe00000（3.6MB）**；
  `<0xa90000`（高熵压缩段）与 `>0xe00000` 均不连续——压缩假设坐实：
  boot 代码把压缩段解压到别处，明文表区原样加载
- 同一曲线在 RAM 中还有多份不一致拷贝（1/8 匹配的那些 hit）——
  推测是管线副本/转换中间态，反查时以全一致份为准
- 该轮实例中：宿主 VA 基址（文件0）= 0x7a62193c4000，位于 QEMU 24GB RAM 区
  偏移 0x5b62aa400 处（RAM 末尾侧）。注意宿主 VA 每轮启动都变，
  必须用 scan-image-bridge.py 重新定位——3 分钟可复现

### 工具

- `ramfx/scan-image-bridge.py`：映像基址定位（gamma-bridge2 转正）
- `ramfx/probe-gamma-region.py`：cpapp-b.bin gamma/曲线区结构侦察
  - 发现 0xce6400 起一条 0x4800 跨度的完美单调 u16 曲线（值域 344→7753+，斜率渐增=凸曲线，典型 gamma 形）
  - 0xce2800 起另一条陡升曲线（5372→62383，近满幅——反 gamma/线性化表？）

### 下一步：描述符反查（当前关键路径）

1. 在明文 RAM 区扫描指针簇——descriptor 是 28B 记录含多个 CP VA，
   指向 gamma/U0D/U01 表；统计 u32 值直方图找簇
2. CP VA ↔ 文件偏移关系：若某指针目标内容=已知 gamma 曲线，立即解出 CP VA 基址
3. U0D 矩阵在运行时工作区（不在映像里），其 CP VA 由描述符指针直接给出——
   与 RAM 扫描已定位的矩阵网格互验
4. a6700 参照：gamma cave CP VA 0x0010B000、U0D slots 0x016F7974、U01 0x016F2864，
   CP VA 空间是小的专用内存（<32MB 量级），FX30 大概率同构

### wildcard 包→槽位映射（CREATIVE_LOOKS.md，CL-4 UX 依据）

- Wild Looks 只是包选择器；具体模拟用**原厂 Creative Look 拨盘**切——
  ST/PT/VV/VV2/FL/IN/SH/BW 八槽被改写含义，标签自动改名，NT/SE 永远原厂
- FL2/FL3 包只改写 IN→FL2、SH→FL3 两槽
- 富士包：ST=Provia PT=Astia VV=Velvia VV2=ClassicNeg FL=ClassicChrome IN=ProNegHi SH=Eterna BW=Acros
- 徕卡包：ST=Classic PT=Contemporary VV=Eternal VV2=M9CCD FL=Chrome IN=Brass SH=Teal BW=MonoHC
- EC_Ref 纪律：PP 槽 desc 20-36 硬编码高光钳制，仿真只能放未钩挂 desc（a6700 用 37-44 + 1/11 + 4/14）

### 描述符解剖（a6700 spec 真值，2026-12-11 提取）

- **描述符 = 28 字节 = 7×u32 LE：前 6 个 u32 同一指针重复，末个为另一指针**
  （a6700 stock 指向 0x00deXXXX 区 ~14.5MB，payload 目标 0x0010XXXX 区）
- desc 表 CP VA 步距 0x1c（28B 密集阵列），a6700 位于 0x010d86xx
- 模式表 = 8B 记录（a6700 在 0x00de08xx）；pmap = 稀疏 14 字节
- FX30 明文区扫描已见同构命中（file 0xba4750: main=0x00df4e2c tail=0x00df64d0）
  及 file 0xbc0000-0xc10000 四个 64KB 密集指针阵列（~8000 指针/区指向 0x1b4xxxx 簇，
  结构为 {cp_va, 递增索引} 对 + 转置步进——功能待定）

### DMA 通道符号（FX30 6.01 libsencore.so 已验证存在）

```
_Z9dmm_allocjPj   vaddr 0xecd0   (= dmm_alloc(u32 size, u32 *handle) -> u64 phys)
_Z8dmm_freej      vaddr 0xeed4   (= dmm_free(u32 handle))
sen_dma_transfer  vaddr 0x13c24  (= sen_dma(dir, src, dst, size); dir0=CP→ARM 1=ARM→CP)
mp_dmm_addr / mp_dmm_handle      全局对象
```
wildcard 调用序列：dmm_alloc(4096,&h)→/dev/mem mmap→sen_dma(0/1,...) 64B 对齐 2048B 块
a6700 CP VA 合法区间 0xc0000..0x3400000（52MB 空间）；dmm 物理地址须在 0x400000000-0x500000000

### CL-2 探针已就绪（ramfx/cp-probe.c，构建哈希 bd9d0236…）

- `--cp-probe` 模式已接入 build-ramfx.sh / start.sh
- 设计：im.elf 内 constructor→线程→等 libsencore 出现→dlsym 解析
  （fallback /proc/self/maps 基址+vaddr）→dmm_alloc→/dev/mem→
  扫 CP VA 0xc0000-0x3400000 每 2KB：可读区域图 + gamma 地标 + Q10 矩阵网格检测
- 全程只读 CP，imlog 输出 FX30_CP_PROBE 行；GLIBC 上限 2.17 合规
- 手写 hexu64 绕开 __isoc23_sscanf/strtoull 陷阱（教训复用）
