# FX30 Card Speed Bypass（实验性）

`cardspeed` 绕过 FX30 对录制媒体传输速率的 inhibition 检查。它只解除“固件认为卡不够快所以禁止/警告”的软件限制，不会让慢卡物理上变快；掉帧、停录或文件损坏风险由使用者承担。

## 逆向依据

FX30 6.01 `usr/lib/libmpr.so`：

- SHA-256：`2ba4e927c2f9eef19802c46adbce8de3902536af300a9827b22356658924e9ce`
- `RateCheck::GetMediaTransferRateInh`：`libmpr+0x103c88`
- 实际比较 helper：`libmpr+0x103c68`

helper 调用语义：

```text
w0 = 当前录制格式所需码率/速率等级
w1 = 媒体报告或测得的速率
w2 = 比较模式
返回非零 = 媒体速率满足要求
```

模块在确认原始 8 字节完全匹配后，把 helper 入口改成：

```text
mov w0, #1
ret
```

这样保留原来的格式分派、日志、错误返回和 `InhBit` 结构，仅让“速率是否足够”判断恒真。补丁前校验失败或 `mprotect` 失败时不会写入。

## 构建

需要 extracted firmware root 作为 sysroot，并有 aarch64 交叉编译器：

```bash
export PILOT_A6700_SYSROOT=/path/to/extracted/firmware/root
export AARCH64_CC=aarch64-linux-gnu-gcc
bash pilot/modules/cardspeed/build.sh
```

产物默认在 `pilot/modules/cardspeed/build/pilot_cardspeed.so`。构建脚本会检查 AArch64、`pilot_module_init`、无 TEXTREL，并输出 SHA-256。

## 部署

按 [Pilot SD 卡部署](../../sd.md) 的通用流程部署。真机必须使用长文件名和 `/pilot/modules.json`；不要使用 QEMU 的 8.3 短名产物。

部署前记录可信构建哈希，先 `--dry-run`：

```powershell
python pilot/fx30_pilot.py sd-deploy pilot/modules/cardspeed/build/pilot_cardspeed.so --card F:/ --sha256 <sha256> --dry-run
```

## 安全边界

- 运行时补丁，不改固件文件，不改卡上的 `libmpr.so`。
- patch 前校验完整 8 字节原机器码；固件不匹配时只记录 `conflict=helper_preimage`。
- QEMU 只能验证模块加载和补丁写入；真实录制效果必须真机验证。
- 对 RAW 连拍缓存清空速度是否有效尚未证明，不能预先假设。
- 媒体实际写入不足仍可能导致丢帧、录制停止或文件损坏。

验收至少应区分：模块是否加载、helper 是否无冲突补丁、录制链是否不再触发抑制、媒体实际写入是否满足格式要求、文件是否完整可解码。前两步不能作为录制成功证据。
