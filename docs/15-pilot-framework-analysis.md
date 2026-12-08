# Pilot 框架分析 —— SD 卡模块化运行时补丁路线评估

> 对象：[Himpq/Pilot](https://github.com/Himpq/Pilot)（已克隆至 `reference/pilot/`）
> 结论先行：**高度契合，可能是本项目的最优真机部署路线；且 QEMU 有望作为
> Pilot 移植/模块开发的模拟验证平台，实现"零真机风险迭代"**。

## 一、Pilot 是什么

索尼 BIONZ XR 机型的 Magisk 式模块化框架：
- **一次性** AP 引导 hook 刷入（最小侵入，工具链自带 preflight 只读预检+备份+回滚）
- 之后全部功能以 `.so` 模块形式放 **SD 卡** `/pilot/modules.json`，开机加载
- **RAM-only 补丁**：模块运行时改写 AP/CP **内存**，不碰持久固件
- 拔卡/禁用模块即还原，crash-safe
- `pilot_sdb` Wi-Fi 无线调试：shell/推文件/读日志/CP 内存，不用反复拔卡冷启

已验证机型 A6700 FW2.00（**FX30 的同代姊妹机**，BIONZ XR 同架构），
A7C2 2.01 适配中。现成模块证明路线可行：`pplut_still`（解锁拍照模式 PPLUT——
**与本项目 RAW 菜单解锁是同性质的功能解锁**）、`video_modes`（运行时改写
视频模式表）、`desqueeze` 等。

## 二、对本项目的意义：部署方式对比

| | 纯 PDT 注入 | 固件补丁刷机 | **Pilot 模块** |
|---|---|---|---|
| 菜单可见性 | ❌（门是固件常量） | ✅ | ✅（运行时改内存里的同字节） |
| 压缩值设置 | ✅ | ✅ | ✅（模块写 backup 或直接钩管线） |
| 持久性 | PDT 持久 | 持久 | 每次开机模块重打（**无状态污染**） |
| 可逆性 | 恢复快照 | 回刷原厂+清 WBI | **拔卡即还原** |
| 刷机风险 | 零 | 全量固件+WBI 红线 | 一次性最小 hook（有官方回滚链） |
| 功能验证失败后追加修复 | 重写 PDT | 重新刷机 | **改 SD 卡文件** |

关键洞察：本项目已逆向出的 **15 字节菜单补丁，地址可以直接平移**——
刷固件是把它们烧进 rodata，Pilot 模块是在内存里改同样的字节。
逆向成果零浪费，部署风险降一个数量级。

## 三、FX30 6.01 移植需要做什么（PORTING.md 四件套）

1. `targets/fx30/patch.json`——AP 引导 hook 点定位。
   **本项目已有全部前置能力**：完整 6.01 固件提取链、appFw.so 逆向设施、
   QEMU 反汇编工作流。A6700 的 patch.json 可作模板，固件结构高度相似
2. CP UIPC v4 适配（可选——RAW 解锁大概率纯 AP 侧就够）
3. SDK 目标头文件——地址常量，我们的逆向产出直接转化
4. 实机预检验证——`prepare-ap` 只读预检先行，官方流程

## 四、QEMU 能模拟 SD 并验证 Pilot 吗——**大概率能，且价值巨大**

### SD 模拟现状（上游已实现）

- fx30-qemu 已有**文件后端虚拟卡**：`file-media-config.c` 选择固件原生
  file backend，每次 session 复制空卡镜像到 `/image_mmca`，
  媒体拓扑按 FX30 真实首槽 RM3 适配——**固件认定有卡插入**
- `ui-card.fat` FAT 卡镜像机制已在运行链中
- host 侧向 FAT 镜像注入文件是成熟技术（mtools 免挂载读写）

### Pilot-in-QEMU 验证链设想

```
1. 离线定位 FX30 6.01 AP hook 点（与真机移植是同一份工作!）
2. 构建 fx30 版 pilot.so，直接放进 QEMU rootfs（模拟器里"刷机"零成本）
3. 虚拟卡 FAT 镜像里放 /pilot/modules.json + rawmenu 模块.so
4. QEMU 启动 → 检查 SD 上 /pilot/log.txt 框架加载日志
5. 验证 RAW 菜单出现（现有帧证据链设施全部复用）
6. 同一张卡+同一份 hook 配置 → 真机——此时已是二次验证而非首次冒险
```

### 诚实的边界

- QEMU virt 不是 CXD90057 SoC：CP 侧 UIPC v4 无法完整验证
  （但 RAW 解锁是纯 AP 用户态内存补丁，不依赖 CP）
- Pilot hook 的内存补丁是纯 Linux 用户态操作——QEMU 跑的就是真实
  FX30 AP Linux 用户态，这部分仿真保真度极高
- 显示/硬件相关模块（desqueeze 那类）在 QEMU 里意义有限，与本案无关

## 五、路线融合建议

```
[现在]  oracle 实验（进行中）→ 提取原厂 setter 的完整 backup 写入集
[并行]  Pilot 移植分析：定位 FX30 6.01 AP hook 点（离线反汇编）
[然后]  QEMU 内验证 pilot.so + rawmenu 模块（SD 注入）
[最终]  真机：preflight → hook 刷入 → SD 模块 → 拔卡可逆
```

三条已有路线（PDT/固件补丁/QEMU）不是被替代而是**汇入**：
PDT 写入集知识 = 模块写值的依据；固件补丁偏移 = 模块内存补丁地址；
QEMU = 全程验证平台。
