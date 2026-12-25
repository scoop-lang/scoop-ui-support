# Scoop UI Support

这里维护 [Scoop UI](https://github.com/scoop-lang/scoop-ui) 和 [Scoop PDF](https://github.com/scoop-lang/scoop-pdf) 使用的原生图形、排版与阅读依赖。Skia 与 PDFium 分开发版，消费端按组件及目标固定版本和摘要。

[上游源码、补丁与许可](vendor/skia/README.md) · [固定源码摘要](vendor/skia/SHA256SUMS) · [预编译包](https://github.com/scoop-lang/scoop-ui-support/releases)

初始源码归档来自 [Scoop UI 181cef2](https://github.com/scoop-lang/scoop-ui/tree/181cef2b74ba9fec6571d46862c1f0e9ad8b84113c24cb85a70d5b8f32ff5ea5/vendor/skia)，保留相同字节及许可。源码镜像与面向使用者的二进制版本分别发布。

## 使用与发布

正式版本附带 `SHA256SUMS` 和 `<component>-<target>.tar.xz`。Skia 归档根目录含 `libscoop_skia.a`、`include/skia/`、`licenses/` 和 `support.json`。SkParagraph、SkShaper、SkUnicode、HarfBuzz、PDF 子集化、SVG、PNG／JPEG／WebP 编解码与 GIF 读取共用一份原生库。不要再链接独立构建的 HarfBuzz。

| 组件 | 适用目标 |
| --- | --- |
| `skia` | macOS arm64 和 x86_64，iOS arm64 设备和模拟器，Linux GNU arm64 和 x86_64，Android ARM64（API 30 起），鸿蒙 arm64，Windows x64 MSVC UCRT 和 LLVM-MinGW 两种 CRT，Wasm GC 的 WebGL 版本 |
| `skia-webgpu` | Wasm GC 的 WebGL + WebGPU 版本，需链接 emdawnwebgpu |
| `pdfium` | macOS、Linux GNU 的 arm64 和 x86_64，iOS arm64 设备和模拟器，Android ARM64（API 30 起），鸿蒙 arm64，Windows x64 的 MSVC 与两种 MinGW CRT，Wasm GC |

两个 Wasm 包都启用 SIMD128。Android、Wasm 与鸿蒙自带的 FreeType 通过 Brotli 读取 WOFF2。其他平台继续采用原有系统字体后端。版本和目标组合由 [发布脚本](scripts/release.py) 校验。

[PDFium 阅读组件](vendor/pdfium/README.md) 从锁定源码构建静态库。归档包含 `include/pdfium/`、`lib/libscoop_pdfium.a`（MSVC 为 `lib/scoop_pdfium.lib`）、源码锁、许可和 `support.json`。仅使用 UI 或调用 SkPDF 生成文件时无需下载。阅读组件通过[独立工作流](.github/workflows/pdfium.yml)发布，和现有 Skia 库可以在同一程序中链接。

## 本地构建

详见[构建说明](scripts/README.md)。以下例子在 Apple Silicon 上运行，GN 和 Ninja 在 PATH 中。

```sh
python3 -m unittest discover -s scripts/tests
target=aarch64-apple-darwin
python3 scripts/build_skia.py --target "$target" --build-dir "tmp/$target"
python3 scripts/release.py pack --target "$target" --prefix "tmp/$target/prefix"
```

本地 UI 维护可设置 `SCOOP_UI_SUPPORT_DIR` 指向本仓库的 `dist/`。常规使用由消费仓库锁定官方版本和各文件摘要，不需要本仓库的源代码及原生编译工具。

[工作流](.github/workflows/release.yml) 在 PR 和普通手动验证时只用 Linux 与 Windows。Android 和鸿蒙在 x86_64 Linux 上分别用 NDK r30 和 Scoop 工具链交叉编译。只有正式发版或手动勾选 `apple` 时才构建四个 Apple 目标，只申请一台 `macos-26` ARM64 主机，在同一作业中依次生成四份 SDK。Intel macOS 通过交叉编译生成。每个目标完成后单独保存归档，源码缓存与 GN 工具在作业内共享。直接推送形如 `v0.1.0` 的版本标签触发 Skia 发布。PDFium 版本请仅在 main 上手动执行 PDFium SDKs 工作流，由它创建标签。手动在 main 上指定新版本时，工作流会在矩阵通过后创建对应标签并发布。留空只做验证。

增加 Android 的 Skia v0.1.2 可用 `android_only` 仅构建新目标，并校验、复用 v0.1.1 已发布的十二份 SDK。对应的[构建和发版命令](scripts/README.md#android-arm64)无需申请 macOS 运行器。

若上一次 main 手动构建因运行器不足中断，可在运行器配置调整后给 `reuse_run` 指定原 Actions run ID。只有构建脚本、固定依赖、工具链和原运行器一致且构建成功的归档会被复用。已更换运行器的目标会重建。上传前校验文件集合与摘要，已发布版本不会覆盖。新增目标或依赖时需同步更新矩阵、许可、源码摘要和消费仓库的版本锁。
