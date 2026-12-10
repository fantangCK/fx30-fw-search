# RAMFX 菜单移植笔记

本文只保留 FX30 6.01 原生菜单移植所需的稳定事实和当前边界。逐轮实验过程不作为文档保存；可复核证据保存在 `evidence/`。

## 1. FX30 与 a6700 的核心差异

a6700 Wildcard 使用红黑树注册非设置描述符；FX30 使用扁平 `gid` 描述符指针数组。不能把 a6700 的树节点、插入函数、高位虚拟 ID 或 GOT 发布方式直接搬到 FX30。

FX30 离线核验结果：

- 非设置描述符查找路径在 `appFw+0x1dbcec0`，通过 `0x47543b0` 加载数组 `0x48123d0`，按 `gid * 8` 取指针。
- `0x1dd13a8` 使用同一数组，并更新 `gid * 0x18` 的并行状态记录。
- 原厂状态初始化 `0x1dd15f0` 扫描 `0x25c0 / 8 = 0x4b8` 个表项；状态记录从 `0x78a7ee0` 开始，到 `0x78af020` 前结束。
- `0x1dd13a8` 查到描述符后无边界检查地写状态记录。高位 ID 会落到状态表外，因此 RAMFX 不扩容描述符表，也不使用未验证的高位 ID。
- `0x4706f30` 指向 `0x277` 控制器的 vtable 组，不是 `gid` 查找表指针。

复核命令：

```bash
python3 ramfx/inspect-menu.py /path/to/original/appFw.so
```

脚本只读并拒绝非原厂哈希。

## 2. 当前 RAMFX 菜单结构

当前实现使用：

- 父项：`0x4b7` 的非设置槽，不改同 ID 的原厂设置槽。
- 行 token：复用原厂 `0x277` 列表使用的 `0x1fc`；不重写其原厂查找槽。
- 展示：当前构建改用普通列表 `0x276`，列表区域为 `x=55 y=46 w=585 h=378`，每页 7 行；不再使用只留四行的 Wi-Fi 列表 `0x277`。
- 描述符：只复制展示字段和可见性条件，不复制原厂选项表、getter 或 setter。
- 发布顺序：先准备查找、工厂调用上下文和生命周期依赖，最后发布菜单行及计数。进程存活期间保留引用对象；不能安全撤销时不发布。

`0x276` 显示调整已交叉编译通过，依赖符号版本为 `GLIBC_2.17`；首屏行数/颜色、第二页和完整按键链仍需帧验收。

## 3. 按键和返回

FX30 按键经独立 GOT 槽分发：

| GOT | 目标 | 功能 |
|---|---|---|
| `0x4799dc0` | `0x259b274` | CONFIRM，激活/打开行目标屏 |
| `0x473e4a8` | `0x259b438` | BTN_RIGHT，打开 `0x2e0` |
| `0x4706080` | `0x2478260` | BTN_LEFT，列表内光标移动 |
| `0x477aaa0` | `0x259b328` | BTN_BACK |
| `0x47c1f28` | `0x259b3b0` | BTN_BACK2 |

实测 MENU 与 LEFT 在 RAMFX 子页内都会归一化到事件 `0xd878`。当前实现把 `0xd878` 定义为取消操作：不调用 setter，并使用 FX30 原件 `0x25d5c18` 的同形 manager/handle ABI 关闭子页。原厂组仍走原 handler。

不要根据共享 hook 的名称推断物理键身份；物理键到 `0xd878` 的归一化发生在更上层。

## 4. 原厂 setter

完整证据表见 [R3 原厂 setter 证据](evidence/r3-static-setters.md)。当前使用的主槽接口：

| 功能 | param | getter | setter | BKID / PDT |
|---|---:|---:|---:|---|
| RAW 主槽 | `0x387` | `0x1e312a0` | `0x1e48e90` | `0x2cf01d3` / `0x913a2` |
| Drive | `0x421` | `0x1e231fc` | `0x1e36a9c` | `0x2cf02ae` / `0x91690` |
| Continuous 速度 | `0x666` | `0x1e25684` | `0x1e36b28` | 见证据表 |

重要边界：

- RAW `0x387` 才是 oracle 写入集对应的 singleton；`0x38d` / `0x393` 是不同 BKID，不能误用。
- 三个 setter 都没有支持表前置检查和值域检查；RAMFX 必须自行白名单值并检查静态照片模式。
- `0x1100 → BKID 0x2cf013b → PDT 0x8ef80` 不在静态 setter/command 直接链内。它是否由后续通知或规则引擎联动，是 setter-only 连拍方案的动态证伪点。
- RAW 直选不更改 File Format，不在双槽上下文写入。
- Burst 只在 Single/Continuous 间切换 Drive；`Drive: Single` 不覆盖已保存的速度档。

## 5. 已验证行为

QEMU 按键、帧和 `FX30_RAMFX` 日志已验证：

- 入口、子页、返回和重进可用。
- RAW 读回链：`5 → 1 → 0 → 5`。
- Burst 读回链：Hi+ `0/0 → 1/0`、Hi `1/0 → 1/1`；另一轮验证过 `0/0 → 1/3 → 0/3`。
- `IMLOG` 提取链可读取 guest `/tmp/im.log` 中的 `FX30_RAMFX` 行。

代表证据：

- `evidence/i1-r1-r2-Cpi9-imlog.txt`
- `evidence/i1-r1-r2-QEgw-imlog.txt`
- `evidence/i1-lshJ-imlog-*.txt`

## 6. 未关闭问题

- Mid 档位一次提交前遇到 QEMU 基线 `mm/slab.c:2984`，不能计为通过。
- `mm/slab.c:2984` 在无 RAMFX 的原厂对照中也出现过，属于 QEMU/索尼内核组合下的环境性问题；出现时应保留日志并重试，不把它归因于某个菜单操作。
- setter 是否导致跨重启持久化、`0x1100` 是否联动、真机 ARW 编码和连拍帧率均需独立验收。
- QEMU 菜单可见、getter 读回或内存写入成功都不等于真机出片/录制验证。

## 7. IMLOG 采集

`navdriver.py` 的 `IMLOG` 命令经串口读取 guest `/tmp/im.log`，要求收到完整定界后才生成正文，并保留原始回包。等待 `NAVLOOP_START` 并在帧中确认 RAMFX 高亮后：

```bash
bash ramfx/menu-back-probe.sh "$RUN"
bash ramfx/menu-back-collect.sh "$RUN"
```

两个脚本必须显式指定同一个 run，不自动选择最新目录。异常监视器、缺失按键边沿、空日志或超时都会中止采集。
