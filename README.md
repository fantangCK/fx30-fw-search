# fx30-fw-search

FX30 固件调查笔记。当前主线是：**在 6.00 固件上验证 FX30 能否输出 lossless compressed RAW**。

本仓库只保存文档和参考资料索引，不保存固件二进制、PDT/BK4 备份、机身唯一信息或解密后的完整分区。

## 当前结论

无损压缩 RAW 有实验价值，但还没有完成真机验证。

依据主要有三点：

1. FX30 6.01 固件的应用层包含完整 RAW type 模型：`LOSSLESS`、`LOSSLESS_L/M/S`、`STILL_RAW_FORMAT_LLC` 都存在。
2. PDT/BK4 中已经存在持久化 RAW type 属性，出厂值是 compressed。
3. FX30 CP 固件包含 LLC 控制代码，关键区域与官方支持 Lossless Comp 的 A6700 高度一致。

风险也很明确：这些证据只能说明路径可能存在，不能证明 Sony 在 FX30 产品上启用了完整链路。

## 文档

- [01 · 无损压缩 RAW 可行性评估](docs/01-无损压缩RAW可行性评估.md)
- [02 · 6.00 PDT 最小实验方案](docs/02-6.00-PDT最小实验方案.md)
- [03 · 边界与不要动的区域](docs/03-边界与不要动的区域.md)
- [04 · 待确认问题](docs/04-待确认问题.md)

## 参考项目

`reference/` 使用 git submodule 固定到当前参考版本，仅作溯源和对照：

- [`reference/fx30-senser-map`](reference/fx30-senser-map) — FX30 服务通道、PDT、连拍、open gate 的实测记录，当前固定到 `800890b`
- [`reference/fx30_fw`](reference/fx30_fw) — FX30 6.01 固件解包和静态功能普查，当前固定到 `bfebe07`

克隆方式：

```bash
git clone --recurse-submodules git@github.com:fantangCK/fx30-fw-search.git
```

已克隆时：

```bash
git submodule update --init --recursive
```

## 版本边界

实验设备按 **FX30 Ver.6.00** 设计。

6.01 已对 PDT 直写做内容校验，修改后的写入会返回 `129`。因此本文档中的 PDT 直写方案不适用于 6.01；6.01 需要走运行时写或 `appFw.so` 补丁/重打包路线。

## 安全约束

- 只在自有设备上操作。
- 写入前必须保留完整 BK4/PDT 快照。
- 一次只改一个变量。
- 出现异常后先恢复，不连续试错。
- 不执行 `0x4003` FORMAT、`0x4006` FIRMUP。
