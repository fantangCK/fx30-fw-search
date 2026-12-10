# Sony ARW 验证工具

这些工具读取 ARW 中的 Bayer RAW 像素载荷，不读取内嵌预览。文件编码和量化证据不能单独证明传感器 ADC 位深。输入文件只读。

命令都从仓库根目录运行。

## 全量检查（默认）

先在 Windows PowerShell 中用 GCC 构建一次。生成的 exe 位于 `bin/`，不入库。无压缩 RAW 的全量扫描还需要运行 Python 环境中安装 NumPy。

```powershell
.\tools\arw\build_arw_verify_tools.ps1
python tools/arw_check.py dumps/arw
python tools/arw_check.py image.ARW --json
```

组件：

- `verify_arw_bitdepth.py`：按编码分发，输出全量像素直方图、精度和量化证据。
- `verify_arw2_libraw.py`：单独运行旧版 cRAW 检查；其 C 解码器实现 dcraw/LibRaw ARW2 算法，但不链接 LibRaw。
- `sony_arw_lossless_verify.c`：解码已支持的索尼无损 RAW tile 布局，并统计包括 padding 在内的全部样本。

全量检查支持旧的 1 字节/像素 cRAW、样本文件使用的索尼无损 tile 布局，以及 16-bit word 单 strip 无压缩 RAW。机器可读输出使用 `--json`。

## 快速抽样检查

只需要 Python，不启动原生解码器。不需要全量扫描时显式使用 `--quick`：

```powershell
python tools/arw_check.py --quick dumps/arw
```
