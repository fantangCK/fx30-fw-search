# FX30 Pilot 菜单插入——作战计划（2025-12-09 测绘成果汇总）

## 参考实现（两个互补来源）
- `reference/pilot/modules/menu_ui/` —— Pilot 官方 menu_ui（模块框架内, 功能全但复杂）
- `reference/wildcard/src/a6700_og_menu_ram.c` —— ★独立单文件 RAM 注入实现, 2816 行自包含,
  零依赖 Pilot 框架, **更适合做 FX30 移植蓝本**(libJiritsu 加载+纯 syscall+GOT 重定向全套)

## a6700 v2.00 已验证偏移（wildcard 硬编码, 结构模板）
```
菜单表:    GOT=0x4EA8A68  TABLE=0x44B8AB0  SIZE=0xF908
           条目 24B: {group_id@0, setting_desc@8, nonsetting_desc@16}
插入点:    操作自定义组 CUSTOM_GROUP_OFF=0xDE68, slot12=0xDF98, stock 12 行
描述符:    DESC_SIZE=0x60  模板 STOCK_DESC_293=0x4BF0090
           +0x00 label RID, +0x0c screen id, +0x20 可见性函数ptr, +0x50 flags
运行时树:  GOT_NONSETTING_TREE=0x4EA32E0 -> TREE=0x8394BE0(data段)
           TREE_INSERT=0x236C014
可见性OK:  VISIBILITY_OK=0x2351858 (恒true函数)
```

## FX30 6.01 实测（本轮新发现）
```
desc 指针索引数组: 0x4807000..0x480fe50, 4554项×8B —— RAW desc 在 entry[246]
  ⚠️ 这是索引数组不是菜单表; 活内存验证值=bias+静态偏移 ✓
RAW 父行 desc:     0x43f6840, stride 推测 0x98(a6700 是 0x60, 布局待重新校验)
  +0x3a 可见性字节(补丁目标), +0x40 子表ptr=0x43eb038, +0x4c 参数ID=0x387
  +0x38/+0x78 rela 指针 -> text(回调)
子表 0x43eb038:    +0x8 疑似条目ID 0x1e71, +0x10/+0x18/+0x20 三个 text 指针(回调)
疑似行表簇:        0x4807268 起 stride 0x18/0x8 混合 169项 —— 但 gid 全 0, 格式未解
                   desc 目标 0x43db1b8/380/548/710/8d8 间距 0x1c8=3×0x98(叶行跳3)
```

## 关键差异警示
FX30 菜单表格式≠a6700 24B 行条目(或组ID编排不同)。纯静态反推已尽,
**下一轮必须上动态分析**。

## 下一轮作战序列（gdb 力量倍增器）
1. **QEMU -gdb 挂接**: run-ui.py 加 `-S -gdb tcp::1234` 变体启动, gdb-multiarch attach
   → 内存扫描全速进行(绕开串口瓶颈), 断点观测菜单渲染
2. **定位运行时树**: 扫内存找 bias+0x43f6840(RAW desc 运行时值)在静态数组外的出现点
   → 树节点/缓存结构现形
3. **定位 tree_insert 等价物**: 树结构找到后反查构造代码; 或在菜单打开时断点追踪
4. **desc 格式精确校验**: 内存里读 RAW desc 全 0x98 字节与静态对比, 确认 +0x3a 语义
5. **插入实验(里程碑)**: gdb 里手动执行插入四步(克隆desc+树注册), 看菜单行出现
   —— 先用 gdb 手动验证, 再固化成模块代码

## 备选捷径（并行考虑）
wildcard 的 libJiritsu 加载机制本身值得移植评估:
FX30 是否也有 libJiritsu/JIT 加载链? 若有则零刷机交付路径成立
(相机插 USB 10 秒装菜单, 拔电池还原 —— 比 Pilot boot hook 还干净)

## P1 已固化资产
`pilot/modules/rawmenu/pilotmod-preload.c` —— 15字节开机补丁原型, QEMU 验证 15/15 写入不崩溃
`dumps/oracle/enqueue.py` + `probe-table2.guest.sh` —— SHX 零转义注入/内存读取链

## 测绘第四轮——gdb 替代方案+宿主内存扫描（2025-12-09 下午）★重大突破

### 基础设施突破（后续所有实验的地基）
- **hostrscan/hosttree/hostmem**（qemu/workspace/）: 直接扫 QEMU 进程内存,
  guest RAM 全速可读 —— 串口瓶颈彻底消除, 24GB 全扫 ~10 秒
- QEMU 启动器已加 `-gdb tcp::1234`（FX30_GDB=1 环境变量, fx30_qemu.py 已打补丁）
- appFw base 本次启动: `0x7f61a31000`（ASLR 在本仿真中确定, 两次启动同值）

### 菜单系统三张表全部定位 ★★★
```
1. id 直查表 = 0x4806ec0（静态, stride-8 指针数组）
   entry[id] → desc 指针; 验证: entry[0x11e] = RAW 父行 desc 0x43f6840 ✓
   覆盖 id 空间 ~4554 项; 起始段 id0/1 → 0x43790f8/0x4379190(stride 0x98 确认)
2. 静态 id 枚举表 = 0x390axxx 区域(rodata)
   连续 u32 id 序列(模式表?): len=105 段 0x296..0x2fe 等 —— 按模式/上下文编组
   对应三槽教训: 不同模式渲染不同行集
3. 描述符 = 0x43xxxxx 区, stride 0x98
   +0x3a 可见性字节(补丁目标), +0x40 行内容结构ptr, +0x4c 参数ID
```

### 运行时结构（活内存实测）
```
- 排序向量群 @0x75558ca00000 区域: {id u64, desc_ptr u64} ×16B 条目,
  固定容量+尾部零空槽 —— 插入友好的结构性证据
  例: 0x2bf..0x2c4 连续 6 项后接零槽(该向量容量>6)
- 行解析对象(孤立区): {id, desc_ptr, →id表基址, ...} 缓存结构, RAW=id 0x11e 双份
- 隐藏行已注册在案: RAW(id 0x11e)隐藏状态也在册 —— 可见性纯粹是字节门控
```

### 关键推论：My Menu 是原生运行时插入路径
相机原生支持用户自定义"我的菜单"(运行时加行)——运行时插入机制必然存在,
 spare-slot 向量极可能就是这个用途。找到原厂"添加到我的菜单"的代码路径
 = 白嫖整套插入逻辑,不用自己逆向树操作。

### 下一次开工的执行序列（按序,勿跳步）
1. **导航关联实验**: QEMU 里打开具体菜单页后立刻扫内存 —— 页面访问触发
   向量构建/更新, 差分对比定位"哪个向量=哪个页"
2. **空槽写入实验**: 往向量零槽写已知可见行 id(如 0x11e RAW), 导航到该页
   观察行是否出现 —— 若出现=插入机制实证, 这是最小决定性实验
3. **静态表逆查**: 若运行时写入被重绘冲掉, 则必须改静态枚举表(0x390axxx)
   —— 弄清表项计数/终止符格式, 找尾部余量或替换不常用行
4. **描述符克隆**: 复制 RAW 父行 desc 到空闲内存, 改 label RID, id 表登记新 id
5. 全部打通后固化成 pilot 模块(pilotmod-preload.c 框架现成)

### RAW 行内容结构备忘（desc+0x40 指向的表, 0x43eb038 样本）
```
+0x00: 0xffffffff 标记; +0x04: 0x56e(屏幕/参数?); +0x08: 0x1e71 条目id
+0x10/18/20: 三个 text 回调; +0x50: 0x1e71+0x4ba 对; +0x58: text ptr
```

## 测绘第五轮——id 引用全图（2025-12-09 傍晚）★验证候选已定位

### hostfindid 扫描结果（id 0x11e=RAW 行, 上下±4 邻居）
```
静态枚举表(rodata COW, 5ae2xx 区):
  @5ae2365bc398: 11a 11b 11c 11d [11e] 11f 120 121 122  ← 连续递增序列
  @5ae2374a267c: ...11d 1e [11e] 1f 11f 20...           ← id+序号对表?
  @5ae23750f3f8: 2 11d 1d 2 [11e] 1e 2 11f 1f           ← 三联结构表

运行时表(堆, 78ea 区) ★减法实验目标:
  @78eaac8007ac: 66 95 c4 f1 [11e] 149 174 19d 1c7     ← ★非顺序显示序行表!
  @78eaac7b0270 / @78eaac7b3ba8: c6 db f2 108 [11e] 137 14e 164 174 (双份)
  @78eaac839130+828+bf20: 10a 10f 114 119 [11e] 123 128 12d 132 (三份,+5等差)
  @78eaac6c1a2c: 11a..11d [11e] 11f 114..116           ← 排序向量群一员
```

### 减法实验——下轮开局第一件事（15分钟可完成）
```
平台: gdbrun104918 实例(无 pilotmod, 稳定) + 15字节已注入(PATCHDONE✓)
      RAW行当前应可见
步骤:
  1. hostwrite 2533 78eaac8007ac 00000000   (零掉显示序行表里的0x11e)
     —— 注意: pid/地址以重新扫描为准,实例若重启需重扫
  2. keypad 导航: MENU→撮影→画質/記録tab→画質/画像サイズ設定
  3. 观察: RAW記録方式行消失 = 行表驱动渲染实证 = 插入只需反向操作
     若仍在 = 该行表不是渲染源,试下一个候选(78eaac7b0270 双份表)
```

### 本轮工具资产（全部入库 qemu/workspace/）
- hostscan/hostrscan/hosttree/hostmem/hostwrite/hostfindid —— 宿主侧全内存IO套件
- findid.py/subtract-exp.py —— python 版(慢,留档)
- gdbstart.sh —— gdb stub 启动器(FX30_GDB=1)
- memscan.c —— guest 内扫描器(备用)
- 稳定平台 cpio: 已剔除 pilotmod(竞态崩溃),preload=menu-observe+file-media-config

### 用户已定产品需求（勿忘）
- Pilot 菜单用英文命名
- 两个开关: RAW file type menu ON/OFF, burst menu ON/OFF
- 最终交付基于 Pilot 框架(boot hook+pilot.so+modules),非定制hack

## 产品规格定案（用户 2025-12-09 最终确认）
```
插入位置: 主菜单最后一个大类「セットアップ(设置)」的子菜单里新增一行 "Pilot"
          —— 不是顶层大类行!
Pilot 页面内容(英文):
  RAW Menu   ON/OFF   → 写15字节可见性组(字节表在 pilotmod-preload.c)
  Burst Menu ON/OFF   → 写连拍可见性字节组
参考: a6700 wildcard 即放在 Setup→Operation Customize 组,同思路
```

## ★★ 段地址转换修正（2026-12-09 v6 破案，推翻既往内存模型）

appFw.so 程序头实测：

```
LOAD R E  p_offset=0x0       p_vaddr=0x0        恒等映射
LOAD RW   p_offset=0x3d13d38 p_vaddr=0x3d23d38  vaddr = fileoff + 0x10000
```

**所有 RW 段目标（描述符 0x43xxxxx、id 表 0x48xxxxx 等）的内存地址
= base + fileoff + 0x10000**，不是 base + fileoff！

- 文件偏移 < 0x3d13d38（text 段，含支持表 0x37e08xx）：不加
- 文件偏移 >= 0x3d13d38（RW 数据段）：加 0x10000
- 内存中的指针值用的是 vaddr——扫描/校验时同样要加

既往"base+静态偏移验证通过"的记录需按此重新校验。
v3/v5 补丁超时根因即此（写偏 64KB，pre-image 永远不符）。
