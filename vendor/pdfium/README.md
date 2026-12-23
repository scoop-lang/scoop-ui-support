# PDFium 的来源与使用范围

本组件使用 [bblanchon/pdfium-binaries 的 chromium/8230 非 V8 构建](https://github.com/bblanchon/pdfium-binaries/releases/tag/chromium/8230)，对应 PDFium `162.0.8230.0`。归档只分发独立动态库、配套头文件、原始构建记录和许可。Apple、Linux 和 Windows 制品均可在 Linux 上重新封装，无需在应用项目内构建 Chromium 工具链。

- [PDFium 源码提交](https://pdfium.googlesource.com/pdfium/+/2be387ab2df44893ceeafda0a692c20c48bad941) 与 [上游打包配方](https://github.com/bblanchon/pdfium-binaries/tree/1534a5845fe94615e981afcc3eb3bc1663c89c80) 分别锁定。`build/revinfo.json` 记录上游依赖版本，`build/VERSION` 和 `build/args.gn` 记录构建输入。该版本按 [默认渲染器设置](https://pdfium.googlesource.com/pdfium/+/2be387ab2df44893ceeafda0a692c20c48bad941/build_overrides/pdfium.gni) 使用 AGG，关闭 Skia、V8 和 XFA。
- [SHA256SUMS](SHA256SUMS) 固定七份输入，与发布页提供的 SHA-256 一一核对。每次打包均验证本地缓存。归档保留 `licenses/pdfium/LICENSE` 及上游 `licenses/` 中全部第三方声明。再次分发时将许可随运行库交给使用者。
- `support.json` 包含 `schema=1`、`component=pdfium`、`target`、`pdfium` 源提交、`version`、`abi=pdfium-c`、`linkage`、`library`、`features` 和 `upstream`。只用本组件内 `include/pdfium` 的公开头文件，按各平台装载匹配的同版本动态库。与图形库联合使用时只通过 C 接口交换字节和几何数据。

| 目标 | 交付路径与使用方式 |
| --- | --- |
| `aarch64-apple-darwin`、`x86_64-apple-darwin` | `lib/libpdfium.dylib`，macOS 13+。按 `@rpath` 配置应用的 Frameworks 目录或显式加载应用内的库。 |
| `aarch64-apple-ios`、`aarch64-apple-ios-sim` | `lib/pdfium.framework`，iOS 17+。嵌入应用并按应用身份签名。两者不能互换。 |
| `aarch64-unknown-linux-gnu`、`x86_64-unknown-linux-gnu` | `lib/libpdfium.so`，glibc。应用打包时保留运行库并按部署路径装载。 |
| `x86_64-pc-windows-msvc-ucrt`、`x86_64-w64-windows-llvm-mingw-ucrt`、`x86_64-w64-windows-llvm-mingw-msvcrt` | `bin/pdfium.dll` 和 MSVC 格式的 `lib/pdfium.dll.lib`。三者共享 x64 DLL，各自的 `support.json` 和归档摘要不同。MinGW 可通过 Windows 装载接口调用。 |

工作流检查每个库的实际格式、处理器和目标平台。Linux 双架构与 Windows x64 另执行[原生测试](../../scripts/tests/pdfium_smoke.c)，覆盖加载文档、提取文字、查询字符框和带行距的 BGRA 绘制。Apple 目标的本地验证见[构建说明](../../scripts/README.md#pdfium)。发布新版本前核实上游版本、源码提交、许可、所有输入摘要、应用的实际加载路径和平台支持范围。鸿蒙和 Wasm 需要独立集成验证。
