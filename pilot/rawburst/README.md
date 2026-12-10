# pilot_rawburst — FX30 RAW 文件类型 + 连拍菜单运行时补丁模块

将本仓库静态补丁（tools/patch_appfw_rawmenu.py 的 5 字节 RAW 档 +
连拍 7 字节）转化为 Pilot 框架运行时补丁：12 个产品门字节在 appFw.so
加载副本中 00→01，经框架 memory_patch API（自带字节验证+mprotect，
RX 段安全，错误固件退化为 CONFLICT 日志而非野写）。

## 关键实现教训

**必须加基址**：appFw.so 被 dlopen 到非零加载偏址，框架 memory_patch
接受绝对运行时地址。模块用 pm_find_so_base 同款逻辑扫
/proc/self/maps 取基址，地址 = base + 静态VA。
首版漏加基址 → 全部补丁打空返回 RANGE——内存取证破案。

## QEMU 验证证据（2026-12-10）

主机侧内存扫描（/root/scripts/scan-gates.py，扫 qemu 进程内存中的
门字节签名，高熵 25/33 非零字节）：
```
continuous_row_vis: sig00=2 sig01=1 <<< PATCHED!
speed_row0_vis:     sig00=2 sig01=1 <<< PATCHED!
```
sig00 残留 = 文件页缓存原始副本（预期）；sig01 = 补丁后的加载副本。
文件原始字节为 00，01 变体唯一解释是模块运行时补丁。

## 验证方法论（可复用）

- 串口取证在 OBS 日志洪峰下不可行 → 主机侧扫描是唯一可靠通道
- 低熵签名（drive_product_sup 5/33 非零）在 24GB 内存中会随机碰撞，
  不足以作证；高熵签名才可作证据
- 崩溃后 qemu 进程常在——guest RAM 是冻结快照，仍可扫描取证
