# 菜单插入机制完全解析（wildcard a6700 逆向）→ FX30 移植设计

2026-12-09 · 来源：`reference/wildcard/src/a6700_og_menu_ram.c` 全文精读

## 一、菜单系统的数据驱动架构（跨机型通用原理）

```
渲染一行菜单的完整链条:

菜单表(menu table)                运行时树(nonsetting tree)
 按组组织,每组固定容量槽位    ←→   排序向量 {group_id u64, desc_ptr u64}
 slot = {group_id, setting_desc,   tree_insert() 注册,供按id解析desc
         non_setting_desc} ×24B
       ↓                                  ↓
   父描述符(parent desc, 0x60B+子项) ←————┘
   +0x00 标签RID  +0x0c 列表屏幕id  +0x20 可见性函数ptr
   +0x28 置零    +0x3a 九个u16=1(可见性槽!)  +0x50 行数
   +0x60 起子项条目,每条16B: {item_id u32, 0, item_desc指针 u64}
       ↓
   项描述符(item desc, 0xB0B)
   +0x00 项标签RID  +0x0c 帮助RID  +0x20 屏幕id
   +0x40 选项数  +0x48 值行指针  +0x58/+0x68 可见性函数
       ↓
   选项行(option row, 0xA0B)
   +0x00 值key  +0x04 值标签RID  +0x0c 帮助RID
   +0x48 索引  +0x80 可见性函数
```

**关键发现——+0x3a 九个 u16 可见性槽**：wildcard 的 normalize_child_desc
把 desc+0x3a 起 9 个 u16 全写 1。这正对应 FX30 补丁的 +0x3a 可见性字节区！
跨机型结构同源实锤——a6700 的逆向结论基本适用于 FX30。

## 二、插入十步（wildcard 实战序列，严格顺序）

```
1. 校验全部 GOT 仍指原厂表 (防重复安装+版本校验,不符即 abort) —— 防变砖L1
2. 克隆原厂模板+整表到自己内存(.bss): 菜单表/页表/accessor vtable/4种desc模板
3. 校验目标槽位为空 (row_count==stock值 且 slot 三字段全0) —— 防变砖L2
4. 构建描述符: init_parent_desc(标签RID+行数) + init_list_row×N + 选项行×M
5. 接线 accessor vtable 钩子 vt[2/4/50/51/82/94/203/206]
   (desc解析/行可见性/行使能/取值/组结构 —— 自定义id走我们的desc)
6. 接线页表钩子 (screen factory: view/controller 工厂函数)
7. 填充菜单表空槽: slot={group_id, 0, parent_desc指针}, 行数+1
8. 装 GOT 钩子 (确认/返回按钮 + setString 文本渲染)
9. tree_insert 注册: 父行 + 每个子项 {group_id, desc_ptr} 进运行时树
10. 发布: 先页表GOT重定向到克隆表, 最后菜单表GOT (依赖顺序不能反!)
```

**为什么 GOT 最后才切**：前九步全部在原厂表旁路构建，系统无感知；
切 GOT 是原子的"上线"动作——这本身就是防变砖设计（构建期任何失败
都无害，系统还在跑原厂表）。

## 三、FX30 移植映射表（已知/未知清点）

| 组件 | a6700 v2.00 | FX30 6.01 状态 |
|---|---|---|
| 菜单表 (组行槽位) | TABLE=0x44B8AB0 SIZE=0xF908, GOT=0x4EA8A68 | ❓ 未定位 —— **首要未知** |
| 行槽格式 | 24B {gid, sdesc, nsdesc} | ❓ FX30 或不同(plan文档警告) |
| 运行时树 | TREE=0x8394BE0, INSERT=0x236C014 | ⏳ 排序向量群已观测(16B条目+空槽), insert函数未定位 |
| id直查表 | (经tree解析) | ✅ 0x4806ec0, entry[id]*8→desc (4554项) |
| 描述符格式 | 0x60/0xB0/0xA0 三型 | ⏳ stride 0x98 已知,字段映射待校验(与a6700不同尺寸!) |
| 可见性槽 | desc+0x3a 九个u16 | ✅ RAW父行+0x3a 实测吻合 |
| VISIBILITY_OK 恒true函数 | 0x2351858 | ❓ 需找等价物(或复用现有可见行函数) |
| 文本RID系统 | setString RID/cstr 两版 | ❓ 英文字符串如何注入(自定义RID or cstr版) |
| 页表(屏幕工厂) | GOT=0x4E48818 | ❓ 未定位 |
| 列表/选项屏幕id | 0x293/自定义 | ❓ FX30 等价id |
| セットアップ目标组 | 操作自定义 slot12 | ❓ 定位setup组的行槽区+空槽 |

## 四、FX30 特异性风险（与 a6700 的差异）

1. **desc stride 0x98 ≠ 0x60** —— FX30 描述符更大,字段偏移不能照抄,
   必须取一个原厂 セットアップ 子菜单父desc做模板解剖(克隆-改字段)
2. **行槽格式未解** —— plan文档: 0x4807268 起 stride 0x18/0x8 混合169项,gid全0
3. **memseg 修正**: 所有 RW 段内存地址 = base + fileoff + 0x10000(v6破案)
4. **可见性启动期缓存** —— 插入必须在菜单系统初始化前完成?
   反证: wildcard/pilot 在a6700上是运行时插入且工作 —— 树注册后新行即可见。
   说明运行时插入可行,缓存论只适用于"改已有行可见性"而非"新增行"

## 五、实验协议（下一轮直接执行）

### 实验1: 定位菜单表（最高优先级）
```
原理: 菜单表槽位含 {group_id, desc_ptr} —— 已知id/desc对是扫描锚点
方法: hostmem 全内存扫描已知 pair:
  RAW父行 id=0x11e, desc文件偏移0x43f6840 → 运行时desc vaddr = base+0x43f6840+0x10000
  扫内存找 24B 结构 [11e*][00][descptr] —— 命中即菜单表组行槽
辅助: セットアップ内原厂行(如version行)的id可从id直查表反查
```

### 实验2: 解剖一个原厂父desc
```
取 セットアップ 某子菜单(如"バージョン")的父desc 0x98字节全dump
对照 wildcard 字段语义逐个确认 —— FX30 字段映射表诞生
```

### 实验3: 手动插入(内存级, 不固化)
```
1. hostwrite 克隆 setup组菜单表段到空闲内存, 加一行(指向自制desc)
2. 自制parent desc: 克隆现有最简父desc模板, 改标签(英文文本注入法待定)
3. tree注册(若insert函数未定位,先试直接写向量空槽)
4. 行数+1 / GOT重定向(若适用)
5. 帧验证: 导航到セットアップ末尾 —— "Pilot" 行出现即机制打通
```

### 实验4: 固化为 pilotmod 模块
机制验证后写成 v7 模块: 构造函数线程等菜单系统就绪 → 执行十步 → 日志

## 六、交付路径终局（两选一,机制验证后决策）

| | Pilot boot hook | wildcard libJiritsu |
|---|---|---|
| 持久性 | 刷一次hook,SD卡模块自治 | 零刷机,USB注入10秒 |
| 风险 | 刷写有砖风险(anti-brick五层兜底) | 拔电池还原,近乎零风险 |
| 前提 | boot hook逆向 | FX30需有libJiritsu链(待查) |
| 现状 | pilotmod v6已打通加载+写内存 | 未开始 |

## 七、id表结构再校准（2026-12-09 晚，实测文件字节）

**id 直查表项不是直接指向描述符**——实测 entry[0x11e]=0x3ee6840(vaddr)，
指向的是 **16 字节记录**（非 0x98 描述符）：

```
entry[0x11d]=0x3ee6830 ┐
entry[0x11e]=0x3ee6840 ├─ stride 0x10 ! 指向16B记录
entry[0x11f]=0x3ee6850 ┘
16B记录内容: {vaddr_ptr u64, 小整数 u32/u64} —— 多级间接结构
  例 0x3ee6840处: {0x34f1438, 3, 0x34f1460, 3...} 像 {ptr,count} 对
```

**层级模型修正**：
```
id → 直查表项(vaddr) → 16B记录{ptr,count} → ??? → 0x98描述符(0x43f6840区)
```

**已证实无矛盾的部分**：
- 0x43f6840 确为真描述符（+0=0x1e71 像标签RID，+0x3a 可见性字节区，
  rawv2 文件补丁此处生效是铁证）
- RW 段 vaddr=fileoff+0x10000（程序头只有2个LOAD段，已核实完整）
- id表项存的是链接时 vaddr，内存中会重定位 = base + 该值

**未解（下一轮）**：
- 16B记录到描述符的解析路径（可能 {数组ptr, count} 按模式索引）
- 这解释了为何扫 desc vaddr 0 命中——desc可能不经直接指针引用

## 八、解析链第三层（同日实测）

16B 记录 = `{数组ptr, count}` —— 指向 **12 字节条目的数组**：

```
id 0x11e → {ptr=0x34f1438, count=3}
数组内容(3条×12B):
  {07, 0x5284, 0x5ace}
  {07, 0x529a, 0x5ace}
  {0x206, 0x32a, 0x32a}
相邻id数组紧凑排列(0x11d@0x34f1410, 0x11e@0x34f1438, 0x11f@0x34f1460)
```

三元组语义未解——高度怀疑与**模式槽位**相关（RAW父行恰有3条=三槽教训的
0x387/0x38d/0x393 三态呼应）。此链路深处逆向收益递减——

**重要战略认知**：插入并不需要完全理解原厂id解析链！wildcard 打法只需：
1. 菜单表格式+空槽位置（内存扫描已知id锚点——实验1,最高优先）
2. tree_insert 等价物（或直接写向量空槽）
3. 一个原厂父desc做克隆模板（解剖0x98字节）
深层解析链分析到此为止，不再深挖。
