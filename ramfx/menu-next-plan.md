# RAMFX 菜单 v2（两级 pseudo-三级）实施记录与测试预案

## 已实现（native-menu.c，构建哈希见交付时日志）

**位置槽位制状态机**：6 个固定槽位（索引 0-5，全落在 stock 表覆盖位内），
4 个 level（CAT/RAW/BURST/LOOKS）。行枚举永远 6 槽静态，level 切换重写：
- 每槽 paint_rows 可用性谓词（raw_available/burst_available/always）
- action_text 标签快照（含 * 当前值标记：RAW/Burst 读原厂 getter，Looks 读 RAM cur_pack）
- descriptor+0x44 count 恒为 6

**行集**：
```
CAT:   RAW Settings / Burst Settings / Creative Looks / Back(关闭)
RAW:   Lossless / Compressed / Uncompressed / Back(回CAT)
BURST: Hi+ / Hi / Mid / Lo / Single / Back(回CAT)
LOOKS: Stock / FL2-FL3 / Fujifilm / Leica / Back(回CAT)  —— CP 引擎为 weak 桩
```

**语义**：ENTER 分类行→进 leaf；ENTER Back/叶级 MENU/LEFT→回 CAT；CAT 级 MENU/LEFT/Back→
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

## QEMU 测试协议（待用户批准）
1. 进 RAMFX 应见 4 行分类页（不多不少——多=可见性 eager，少/乱=枚举 eager）
2. ENTER Creative Looks → 5 行；ENTER Fujifilm → imlog 应有 FX30_RAMFX_LOOK pack=2 engine=stub
3. MENU 从 leaf 回 CAT；再 MENU 关列表回父页
4. ENTER RAW Settings → 4 行；ENTER Compressed → getter 读回 + 关列表
5. 帧证据 + imlog LEVEL/CONFIRM/REFRESH 行
