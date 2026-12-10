# R3 离线逆向：RAW / 连拍原厂 setter 静态结论

日期：2026-12-10。对象：`qemu/firmware/rootfs/usr/lib/appFw.so`，
SHA-256 `72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883`。
本轮只做 Windows 侧离线读取、Capstone 反汇编和既有 BK4 快照对照；未启动 WSL/QEMU，未修改 `pilot/`。

地址均为 appFw ELF VA。菜单数据第二 LOAD 的文件偏移通常是 `VA - 0x10000`，代码第一 LOAD 中 VA 与文件偏移相同。

## 1. 总结论

1. **三个目标 setter 都没有 setter 级支持表前置检查。**
   `RAW=0x1e48e90`、Drive=`0x1e36a9c`、速度=`0x1e36b28` 从入口到写入路径没有条件分支；
   直接调用序列均不访问整参数支持查询 `0x295f20c` 或逐值支持查询 `0x295fa9c`。
2. **也没有 enum 范围检查。** setter 把 `w0` 原样同步到当前值和 backup 镜像。
   RAMFX 必须自己把输入白名单化；RAW 只允许 `0/1/5`（首版），速度只允许 `0..3`，Drive 只允许 `0/1`。
3. **直接 setter 与原厂 command executor 的核心写入体一致。** command 外层多做命令事务/记账，
   但核心仍是同一套 `0x2f71754` backup 写入 + 当前/备份镜像同步 + `0x275a768` + `0x2759b70`。
   因此“RAMFX 行调原厂 setter”是合理第一路线；是否需要补 command envelope 要在 QEMU 对照中证伪。
4. **RAW 单例目标确实是参数 `0x387`。** appFw 参数元数据把 `0x387` 映射到 BKID
   `0x2cf01d3`，既有 BK4 快照中该 BKID 的文件偏移是 `0x913a2`。
   槽位参数 `0x38d/0x393` 是不同 BKID，不可误用。
5. **连拍存在内部配对参数 `0x1100`。** `0x1100 → BKID 0x2cf013b → PDT 0x8ef80`，
   而 Drive `0x421 → BKID 0x2cf02ae → PDT 0x91690`。静态 setter/command 直接链未写 `0x1100`；
   它是否由后续通知/规则引擎联动，是 setter-only 方案的首要动态证伪点。

## 2. RAW File Type（参数 `0x387`）

### 菜单描述符

| 项 | 值 |
|---|---|
| parent data view | `0x4406848`（outer 记录为 `-0x20`） |
| item count / items | `7 / 0x43eb038`，stride `0x98` |
| param / parent command | `0x387 / 0x186d` |
| display callback | `0x1de42d0` |
| getter / setter / command callback | **`0x1e312a0 / 0x1e48e90 / 0x1e4fb88`** |
| parent validity | `0x1e31118` |
| whole-parameter support bool | `0x37e0894 = 0`（VA=FILE） |

行值：`0=Uncompressed`、`1=Lossless Comp`、`2/3/4=Lossless Comp L/M/S`、`5=Compressed`。
首版 RAMFX 只应暴露 `0/1/5`；L/M/S 是高分辨率机身行，FX30 26MP 不作为首版目标。

### getter/setter 运行内存

| 对象 | 地址 |
|---|---|
| 当前值 u32（getter `0x1e312a0` 读取） | `0x831da10` |
| backup 镜像 u32 | `0x831da14` |
| validity 状态基址 | `0x831da14`；行回调读 `base+9+value` |
| BKID / PDT 偏移 | `0x2cf01d3 / 0x913a2` |

`0x1e312a0` 只在原锁内调用 `0x2934658` 并读取 `[0x831da10]`。
`0x1e48e90` 的关键顺序：

```text
0x1e48ed4 mov w21,#0x387
0x1e48ee0 bl  0x1e48d44      ; 写入 helper
0x1e48ee8 bl  0x1e48ccc      ; dirty 时进入 0x275a768
0x1e48ef0 bl  0x2759b70      ; 原参数通知
```

`0x1e48d44` 只做：`0x2f71754(...,0x387,...,4)`，随后把输入同时写入
backup 镜像 `0x831da14` 与当前值 `0x831da10`，并置 dirty 字节。无比较、无支持表查询、无 validity 调用。

### 不要用错槽位参数

appFw 元数据表（`0x40eed30` 起，stride `0x28`）确认：

| param | 元数据 | BKID | 既有 BK4 偏移 |
|---|---|---|---|
| `0x387` | `0x40eed30` | `0x2cf01d3` | `0x913a2` |
| `0x38d` | `0x40eee20` | `0x2cf01df` | `0x913cc` |
| `0x393` | `0x40eef10` | `0x2cf01eb` | `0x913f6` |

oracle 的“唯一写入 singleton `0x913a2`”只对应 `0x387`。
RAMFX 的 RAW 行若要复现该写入集，应调用 `0x387` 的 setter `0x1e48e90`，
不是 slot1/slot2 的 `0x1e48e14` / `0x1e48d98`。

## 3. Drive Mode / Continuous Shooting（参数 `0x421` + 速度 `0x666`）

### Drive 菜单描述符

两个 parent 共享同一 20 行表，是产品布局变体，不是两个功能：

| parent data view | owner | FX30 列7 | items |
|---|---:|---:|---|
| `0x432dce0` | `210/0xd2` | 1 | `0x4325cf8`, count 20, stride `0x98` |
| `0x4323398` | `211/0xd3` | 0 | 同上 |

共同接口：getter / setter / command callback =
**`0x1e231fc / 0x1e36a9c / 0x1e4cc48`**；param=`0x421`，parent command=`0x16af`。

目标行是 item1：

| 行 | 值 |
|---|---|
| row VA / FILE | `0x4325d90 / 0x4315d90` |
| ID / label | `0x274 / Cont. Shooting` |
| model value / param / row command | `1 / 0x421 / 0x16b0` |
| speed getter / setter / command | **`0x1e25684 / 0x1e36b28 / 0x1e51d88`** |
| speed subitems | `0x4383280`, count 4, stride `0x50` |

item2 (`0x4325e28`) 也是 value=1 的无子项版本；RAMFX 需要速度直选时以 item1 语义为准。

### 速度子项（param `0x666`）

| value | 名称 | row VA | validity |
|---:|---|---|---|
| 0 | Continuous Shooting: Hi+ | `0x4383280` | `0x1e2564c` |
| 1 | Continuous Shooting: Hi | `0x43832d0` | `0x1e25614` |
| 2 | Continuous Shooting: Mid | `0x4383320` | `0x1e255dc` |
| 3 | Continuous Shooting: Lo | `0x4383370` | `0x1e255a4` |

整参数支持：`0x666` 在 `0x37e0cd0` 的记录为 `(param=0x666,bool=0)`，bool 字节 `0x37e0cd4`。
四个速度值没有专用逐值拒绝项而走缺省允许；运行时 inhibition 仍独立于产品支持。

### Drive/速度运行内存与 BKID

| param | 当前值 u32 | backup 镜像/状态基址 | BKID | 既有 BK4 偏移 |
|---|---|---|---|---|
| Drive `0x421` | `0x831ebd8` | `0x831ebdc` | `0x2cf02ae` | `0x91690` |
| speed `0x666` | `0x8321714` | `0x8321718` | `0x2cf04b7` | `0x91e90` |

Drive validity 读取 `0x831ebdc + 9 + value`；速度 validity 读取 `0x8321718 + 9 + value`。

### setter 形状

`0x1e36a9c`（Drive）与 `0x1e36b28`（speed）结构相同：

```text
lock ctor
ptr getter pair
0x2f71754(...,param,...,4)
输入值同时写 backup 镜像与当前值
0x275a768(param)
0x2759b70(param)
unlock/destructor
```

全程无 `cmp`/范围检查，无 `0x295f20c/0x295fa9c` 调用，无 validity callback 调用。

## 4. command callback 与 setter-only 的差异

原厂 command callback 的核心 executor 与 setter 写入体一致：

- RAW：`0x1e4fb88 → 0x27c1330 → 0x27c12b4`；`0x27c12b4` 对 `0x387` 执行同一 helper `0x1e48d44`。
- Drive：`0x1e4cc48 → 0x27cd090 → 0x27cd02c`；后者对 `0x421` 执行同一写入形状。
- speed：`0x1e51d88 → 0x27cd1d4 → 0x27cd124`；后者对 `0x666` 执行同一写入形状，并额外通知 `0x421`。

差异是 command envelope 还调用 `0x2f717dc / 0x2f73c7c / 0x2f73e98 / 0x2f718c0 / 0x2a9eb00` 等命令事务函数。
这些旁路是否影响当次拍摄或联动字段，静态上不能关闭；第一轮 RAMFX 可先 setter-only，但必须与 command 路径做对照。

## 5. 支持/validity 被绕过的准确含义

直接调 setter 会绕过三层 UI/规则防护：

1. 产品支持表：RAW whole `0x37e0894=0`、速度 whole `0x37e0cd4=0`、Drive value=1 逐值 `0x37a963c=0`。
2. 菜单产品列显隐。
3. 运行时 inhibition/validity 字节。

前两层是 RAMFX 的目标，绕行符合路线；第三层包含运行时状态，不能视为纯产品阉割。
因此 RAMFX 至少要在自己的分发层做：

- still 模式 gate（沿用现有 general shooting mode getter，不在 movie/播放/设置过渡态写）；
- enum 白名单；
- 写前 getter 快照，写后 getter 读回；
- 提供恢复原值的行/操作。

## 6. 必须动态证伪的开放点

1. **RAW setter-only 是否与原菜单 oracle 写入集一致**：
   调 `0x1e48e90(1)` 后读 `0x831da10/0x831da14`、BKID `0x2cf01d3`，并确认 `0x913a4` 数组不动。
2. **RAW 单字节是否让当次拍摄生效**：已有真机 PDT 证明“cold boot 后管线读该值”，
   但 RAM setter 热写后的当次拍摄是否无需额外 command envelope，QEMU 无 CMOS 不能终审，只能先验证状态/通知链。
3. **Drive setter-only 是否联动 `0x1100/BKID 0x2cf013b/PDT 0x8ef80`**：
   静态 setter/command 直接链不写它。若通知规则也不联动，原 PDT 双字段经验说明 setter-only 可能不足以完整复现连拍。
4. **速度写入顺序**：预期是 Drive `0x421=1` 与 speed `0x666=n` 都要写；顺序、通知依赖和是否必须先 Drive 后 speed 未闭合。
5. **command envelope 是否必要**：用同一初始状态分别测 setter-only 与 command callback/executor，比较 getter、backup、通知和拍摄页图标。

## 7. R1/R2 实施建议（静态结论范围内）

- R1 RAW 行：拷 getter `0x1e312a0` / setter `0x1e48e90`；选项首版 `Compressed(5) / Lossless(1) / Uncompressed(0)`。
- R2 连拍行：一行写 Drive `0x1e36a9c(1)`，再用 speed `0x1e36b28(0..3)` 表达 Hi+/Hi/Mid/Lo； Single 恢复写 `0x1e36a9c(0)`。
- 不使用菜单显隐补丁，不复制产品 flags，不改支持表；这些都是静态 UI 层拒绝来源，不是 setter 前置条件。
- command callback 暂不接线，除非动态证明显示 setter-only 与原厂 command 路径有实质差异。
