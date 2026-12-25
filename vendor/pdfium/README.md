# PDFium 静态 SDK

版本 `162.0.8230.0` 对应 [PDFium 提交 2be387ab](https://pdfium.googlesource.com/pdfium/+/2be387ab2df44893ceeafda0a692c20c48bad941)。消费端只需选择对应的 `pdfium-<target>.tar.xz`，无需 Chromium 工具链或运行时库搜索路径。

## 构建边界

[锁文件](sources.json) 记录 PDFium 和所需 DEPS 的上游仓库、提交、相对目录及 SHA-256。Gitiles 生成的 tar 会写入请求时间，同一提交的压缩字节会变化。目录摘要对相对路径排序后，逐项向 SHA-256 输入路径的 UTF-8 字节、一个零字节及文件内容的 32 字节 SHA-256。单文件条目使用解码后文件的 SHA-256。缓存命中及离线构建同样校验。请在更新版本时同时审查锁文件、许可表、[源文件清单](files.cmake) 和兼容修改。

[CMake](CMakeLists.txt) 按上游生产目标编译解析、编辑、渲染、文字、批注、表单及保存模块。以 AGG 和 FreeType 绘制，包含 ICU 双向文字、HarfBuzz 字体子集、JPEG、OpenJPEG、Brotli、zlib 和 Little CMS。关闭 V8、XFA 和 PDFium 的 Skia 后端。PDF 写入端可以继续使用独立的 Skia SDK。

同一进程内两份 HarfBuzz 的功能集不同。[私有编译单元](hb.cc) 把 PDFium 的子集化实现及其 C++ 模板放入独立命名空间。[符号清单工具](../../scripts/pdfium_symbols.py) 读取同一工具链为 FreeType、Brotli、zlib、三个采样精度的 JPEG、OpenJPEG 和 Little CMS 生成的定义。编译这些库与 PDFium 的调用方时强制包含同一份私有名称表。Chromium 自带的 `Cr_z_` 等前缀在 Skia 内也存在，必须继续隔离。ICU 使用库后缀，并在 C++ 名字修饰前隔离没有进入上游改名表的全局类型及平台函数。最终归档直接包含目标对象，保留 PDFium、Scoop 扩展及 C++ 运行库各自的 ABI。

发布前将每个目标和[锁定的 Skia SDK](skia-v0.1.2.sha256) 做强符号交集检查，Wasm 同时检查默认版及 WebGPU 版。Mach-O、ELF 和 Wasm 排除弱定义。Windows 下 `llvm-nm` 会把可合并的内联函数也显示为 `T`，因此按 [COFF 节辅助记录](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format#comdat-sections-object-only) 判定可合并性，`NODUPLICATES` 仍按强定义检查。

## 包内容

| 路径 | 内容 |
| --- | --- |
| `lib/libscoop_pdfium.a` | 常规静态归档，包含两个 LLVM-MinGW CRT 各自的构建 |
| `lib/scoop_pdfium.lib` | 仅供 x64 MSVC UCRT 使用的静态 COFF 归档 |
| `include/pdfium/*.h` | 上游 C 头文件及 [scoop_pdfium.h](extensions/scoop_pdfium.h) |
| `support.json`、`build/sources.json` | SDK 目标、能力、链接方式和源码锁 |
| `licenses/` | Scoop UI Support 与各原生依赖许可 |

扩展和 PDFium 内部对象一起编译，仅在边界传递公开 C 句柄、整数和缓冲区。签名扩展枚举嵌套字段并在工作副本上预留签名位置，证书处理和签名计算由调用方负责。页面扩展在移动或删除前规范化目的地，并在导入时迁移表单、链接和书签。失败后调用方丢弃工作副本。

## 链接

使用目标 C++ 链接器。Apple 增加 CoreGraphics 和 CoreFoundation，Windows 增加 advapi32、gdi32、user32。Linux 使用 pthread 和 dl。Android ARM64 从 API 30 起使用 NDK 的静态 libc++，使用 PDFium 的 Android 字体发现实现和 POSIX 文件访问实现。鸿蒙使用 Scoop 对应的 C++ 共享运行库。Wasm GC 与 Skia 共用 Emscripten 的 Wasm 异常和 longjmp 配置。

[构建与发布步骤](../../scripts/README.md#pdfium) 包括如何从安装包强制链接全部成员，以及如何仅发布 PDFium。
