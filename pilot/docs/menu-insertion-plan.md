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
