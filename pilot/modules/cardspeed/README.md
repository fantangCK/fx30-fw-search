# FX30 Card Speed Bypass（实验性）

目标：绕过 FX30 对录制媒体传输速率的 inhibition 检查。它只解除“固件认为卡不够快所以禁止/警告”的软件限制，不会让慢卡物理上变快；掉帧、停录或文件损坏风险由使用者承担。

## 逆向依据

FX30 6.01 `usr/lib/libmpr.so`：

- SHA-256：`2ba4e927c2f9eef19802c46adbce8de3902536af300a9827b22356658924e9ce`
- `RateCheck::GetMediaTransferRateInh`：`libmpr+0x103c88`
- 实际比较 helper：`libmpr+0x103c68`

helper 原代码：

```text
103c68: tst w2, #0xff
103c6c: b.eq 103c7c
...
```

调用语义：

```text
w0 = 当前录制格式所需码率/速率等级
w1 = 媒体报告或测得的速率
w2 = 比较模式
返回非零 = 媒体速率满足要求
```

模块只把 helper 入口 8 字节改成：

```text
mov w0, #1
ret
```

这样保留原来的格式分派、日志、错误返回和 `InhBit` 结构，仅让“速率是否足够”判断恒真。

## 安全边界

- 运行时补丁，不改固件文件，不改卡上的 `libmpr.so`；
- patch 前校验完整 8 字节原机器码，固件不匹配时只记录 `conflict=helper_preimage`；
- QEMU 只能验证模块加载和补丁写入；真实录制效果必须真机验证；
- 对 RAW 连拍缓存清空速度是否有效尚未证明，不能预先假设。
