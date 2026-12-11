# RAMFX 菜单 v2（两级 pseudo-三级）实施记录与测试预案

## ✅ v2 测试通过（2026-12-11，run ramfx-native-20261211-093347-5a1M）

**全部主假设成立**，lazy visibility / 位置槽位 / 状态机 一次通过：

- CAT 页正好 4 行（frame-005），DOWN 光标正常移动（frame-006）
- ENTER Burst Settings → BURST 6 行，`Drive: Single *` 正确标记当前值（frame-007）
- 叶级 MENU → 回 CAT 4 行（frame-008），why=shortcut2
- ENTER Creative Looks → LOOKS 5 行，`Looks: Stock *` 初始正确（frame-010）
- ENTER FL2-FL3 → imlog `FX30_RAMFX_LOOK pack=1 engine=stub`，列表关闭回父页（frame-012）
- 重进后 `*` 已移到 FL2-FL3（frame-016）——状态持久 + 标签快照正确
- 再选 Stock → `pack=0 engine=stub`，全程零崩溃零异常

imlog 关键序列：`CONFIRM slot/level/action/value` → `LEVEL=N why=open count=N` →
`REFRESH flags=0x1` → `RETURN phase=request/leave` 全部符合设计。
注意：count 日志值是 level_count（CAT 曾 4/BURST 6/LOOKS 5），与枚举槽位数 6 无关。

## v3 变更（2026-12-11，用户反馈）

- **去掉全部 Back 行**——MENU/LEFT 已逐级返回，Back 行冗余。新行数 CAT=3 RAW=3 BURST=5 LOOKS=4
- **artifact 改名 `ramfx.so`**（原 wildcard-fx30.so 是模仿 wildcard 加载方式的历史遗留）
- 构建哈希 b2a6a19df6ed0d0a6f716cd040413b5af57fcce9f561f72aa31afe44f783289d

## 已实现（native-menu.c，构建哈希见交付时日志）

**位置槽位制状态机**：6 个固定槽位（索引 0-5，全落在 stock 表覆盖位内），
4 个 level（CAT/RAW/BURST/LOOKS）。行枚举永远 6 槽静态，level 切换重写：
- 每槽 paint_rows 可用性谓词（raw_available/burst_available/always）
- action_text 标签快照（含 * 当前值标记：RAW/Burst 读原厂 getter，Looks 读 RAM cur_pack）
- descriptor+0x44 count 恒为 6

**行集**（v3 起无 Back 行）：
```
CAT:   RAW Settings / Burst Settings / Creative Looks
RAW:   Lossless / Compressed / Uncompressed
BURST: Hi+ / Hi / Mid / Lo / Single
LOOKS: Stock / FL2-FL3 / Fujifilm / Leica  —— CP 引擎为 weak 桩
```

**语义**：ENTER 分类行→进 leaf；叶级 MENU/LEFT→回 CAT；CAT 级 MENU/LEFT→
关列表；叶行 ENTER→原厂 setter（Looks 调 ramfx_apply_look_pack 弱符号桩）→关列表。

**关键机制与假设**：
1. 可见性 trampoline：slot_visible_N 读 level_count[cur_level]——若原厂在 paint 时
   lazy 求值（大概率，亮灰 availability 已实证 lazy），隐藏槽不占位、切换即正确
2. 文本位置映射：set_text 对 ACTION_RID+i 与 stock_rids[0..5] 都按槽位查 action_text——
   光标解析线程（绕过线程局部替换）走到 stock rid 时位置语义仍正确
3. force_repaint：捕获原厂 refresh 末次 flags，切换后主动调一次（若崩溃/无效则靠
   事件后自然重绘，日志可分辨）
4. 未回归项：memset(+0x2b,1,9) 亮行、SCREEN_NONE、preimage 九项、GOT 钩子原样

**已知风险与退路**：
- 若枚举与可见性都是构造时缓存 → 切换无效（画面不动）。退路=close+重进：
  ENTER 分类行时设 pending_level 后 close_list，list_ctrl 重进时消费 pending_level
  代替复位 CAT。实现量小，测试证伪后再上
- 隐藏行可能仍占光标位（原厂谓词语义未知）——表现为 DOWN 键「卡住」，同样待测试

## v3 回归要点（下次开机验证）
1. 进 RAMFX 应见 **3 行**分类页（无 Back）
2. 叶级 MENU 逐级返回语义不变
3. RAW 路径实测（v2 测试未覆盖 RAW Settings 内部）
