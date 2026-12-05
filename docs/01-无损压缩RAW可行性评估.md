# 01 · 无损压缩 RAW 可行性评估

## 结论

FX30 存在启用 lossless compressed RAW 的可能性，建议做一次最小范围的真机实验。

当前不能把结论写成“可解锁”。模型存在。持久化字段存在。底层 LLC 代码存在。下一步还差关键证明：FX30 的 still-image pipeline 是否实际消费 lossless 参数。

## 当前出厂状态

FX30 官方文档只描述 12 bit RAW，菜单中没有 RAW File Type 项。现有样本表现为 Sony compressed RAW，即传统有损压缩。

A6700 是主要对照机型：同为 26 MP APS-C / BIONZ XR 世代，官方菜单提供 Lossless Comp 和 Compressed 两种 RAW 类型。

## 证据 1：应用层模型存在

FX30 6.01 `appFw.so` 中可以确认以下符号或字符串：

```text
STILL_IMAGE_RAW_FILE_TYPE_COMMON_LOSSLESS
STILL_IMAGE_RAW_FILE_TYPE_COMMON_LOSSLESS_L/M/S
STILL_RAW_TYPE_LOSSLESS
STILL_RAW_FORMAT_LLC
ConvertModelValues2stillInfoParam(... setting_still_raw_file_type_t ...)
EVENT_REMOTE_RAW_FILE_TYPE
```

这说明应用层保留了 RAW type 的统一模型。字符串本身不能证明功能可用。这里多了一层证据。模型参数转换存在。远端事件字段也存在。

## 证据 2：PDT/BK4 中存在持久化字段

BKID 注册表中相关内部 id：

| 名称 | 内部 id |
|---|---:|
| `BKID_APP_setting_still_raw_file_type` | `0x01D4` |
| `BKID_APP_setting_still_raw_file_type_slot1` | `0x01E0` |
| `BKID_APP_setting_still_raw_file_type_slot2` | `0x01EC` |
| `BKID_APP_extern_menu_still_raw_compress_mode` | `0x0104` |

BK4 属性全号使用 `0x02CF` 前缀。当前最关键的字段是：

| BK4 属性 | 文件偏移 | 出厂值 |
|---|---:|---|
| `0x02CF01D4` | `0x913A4..0x913A7` | `05 05 05 05` |
| `0x02CF01E0` | `0x913CE..0x913D1` | `05 05 05 05` |
| `0x02CF01EC` | `0x913F8..0x913FB` | `05 05 05 05` |
| `0x02CF0104` | `0x8EF04` | `1D` |

`VAL_setting_still_raw_file_type_*` 的顺序支持以下解释：

| 值 | 含义 |
|---:|---|
| `0` | uncompressed |
| `1` | lossless |
| `2` | lossless L |
| `3` | lossless M |
| `4` | lossless S |
| `5` | compressed |

A6700 出厂备份中对应字段同样是 `05`。A6700 默认仍为 compressed，用户需要手动切换 Lossless Comp，因此这个对照支持 `5 = compressed` 的解释。

`cap=4` 不是四份重复副本。`attr=0xC0` 含 array 标志。PMCA 对这类属性的说明是：数组长度为 `0x3e000c + 1`。FX30 的 `0x3e000c=03`，所以长度是 4。A6700 的 `0x3e000c=0C`，对应长度是 13。两处完全吻合。高置信度解释：index0 是当前设置，后续元素是记忆槽/设置槽。首轮只写 `0x913A4`。

## 证据 3：CP 固件包含 LLC 控制代码

FX30 `cpapp-b.bin` 中存在：

```text
MTG_REG_LLC_STATUS
MTG_REG_LLC_CNT
MTG_REG_LLC_INI
MTG_REG_LLC_STP
MTG_REG_LLC_SWMODE
MTG_REG_LLC_LTSEL
mtg_llc_set_param
mtg_llc_get_param
mtg_llc_get_status
mtg_llc_get_output_cnt
```

A6700 `cpapp-b.bin` 中存在同一组符号。以 `mtg_llc_set_param` 为中心的约 4 KiB 区域内，按 64 字节块比较，128/128 块一致。

这说明 FX30 CP 固件并非只残留字符串。它带有与 A6700 高度接近的 LLC 控制实现。硬件可行性提高。仍有一段未证明。ARW writer、buffer 配置、sensor readout 是否完整接通，需要实机结果。

## 首轮选择值 `1`

第一轮建议使用 generic lossless：

```text
0x02CF01D4: 05 -> 01
```

原因：

- A6700 菜单只暴露一个 Lossless Comp 选项，不暴露 L/M/S 三档。
- `LOSSLESS_L/M/S` 可能涉及分辨率派生或更新机型模型，失败面更大。
- `01` 是最小变量，可以先把“是否支持 LLC”与“是否支持尺寸变体”拆开。

## 与 pixel shift 的区别

pixel shift 属于新增拍摄模式，涉及菜单、初始化、状态机和异常处理。只写 BK4 值很难补齐整条链路。

RAW type 是现有 still-image pipeline 的文件写出参数。它不新增拍摄模式。先通过 validation。再由 MPR/still pipeline 消费。满足这两步后，即使菜单不可见，也可能直接生效。

这是本方向比 pixel shift 更值得试的原因，但不是成功保证。

## 当前判断

| 层级 | 判断 |
|---|---|
| 硬件/CP 支持 | 有较强迹象 |
| appFw 模型 | 存在 |
| PDT 可配置性 | 字段存在，默认值明确 |
| 直写后实际出 lossless | 未验证 |
| 菜单可见性 | 与首轮实验无关，后续单独处理 |

下一步不是继续堆静态分析。先做可控写入实验。再拍一张 RAW。最后按结果分层：参数被接受并消费；参数保留但未消费；参数被运行时归一化。
