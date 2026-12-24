# Skia 图形与段落依赖

固定 Skia revision 为 `f326a1e25fc736704063922b9ce76b527b1c5efe`。2026-10-31 检查其主线与模块接口，使用这一版 DEPS 指定的依赖组合，避免独立升级 shaping 与段落引擎。

| 输入 | 上游固定来源 |
| --- | --- |
| Skia | [google/skia](https://github.com/google/skia/tree/f326a1e25fc736704063922b9ce76b527b1c5efe) |
| HarfBuzz | [harfbuzz/harfbuzz](https://github.com/harfbuzz/harfbuzz/tree/9cb1fee51069b206effb4736e443b038d230789d) |
| ICU | [Chromium ICU](https://chromium.googlesource.com/chromium/deps/icu/+/d578f2e8b7bd5938e21cfb6bf15c079e0aa5b738) |
| Expat | [libexpat/libexpat](https://github.com/libexpat/libexpat/tree/6154446fccefbf3ca644894f598969113b0c7bcd)，用于 Skia SVG XML 解析 |
| libpng | [pnggroup/libpng](https://github.com/pnggroup/libpng/tree/d5515b5b8be3901aac04e5bd8bd5c89f287bcd33) |
| libjpeg-turbo | [Chromium libjpeg-turbo](https://chromium.googlesource.com/chromium/deps/libjpeg_turbo/+/e14cbfaa85529d47f9f55b0f104a579c1061f9ad) |
| VulkanMemoryAllocator（Linux GNU） | [GPUOpen-LibrariesAndSDKs/VulkanMemoryAllocator](https://github.com/GPUOpen-LibrariesAndSDKs/VulkanMemoryAllocator/tree/eb744ea7a2b17040121b4bbb4d6f9e8a77e3cae7)，与 Skia DEPS 一致，附 [MIT 许可](VulkanMemoryAllocator-LICENSE.txt) |
| D3D12MemoryAllocator（Windows） | [GPUOpen-LibrariesAndSDKs/D3D12MemoryAllocator](https://github.com/GPUOpen-LibrariesAndSDKs/D3D12MemoryAllocator/tree/169895d529dfce00390a20e69c2f516066fe7a3b) |
| SPIRV-Cross（Windows） | [KhronosGroup/SPIRV-Cross](https://github.com/KhronosGroup/SPIRV-Cross/tree/b8fcf307f1f347089e3c46eb4451d27f32ebc8d3) |
| libwebp | [webmproject/libwebp](https://github.com/webmproject/libwebp/tree/845d5476a866141ba35ac133f856fa62f0b7445f)，含静态编解码实现 |
| Brotli | [google/brotli](https://github.com/google/brotli/tree/6d03dfbedda1615c4cba1211f8d81735575209c8)，自带 FreeType 的 WOFF2 解码 |
| Wuffs | [google/wuffs-mirror-release-c](https://github.com/google/wuffs-mirror-release-c/tree/e3f919ccfe3ef542cfc983a82146070258fb57f8)，用于 GIF |
| zlib（Windows、Wasm） | [Chromium zlib](https://chromium.googlesource.com/chromium/src/third_party/zlib/+/646b7f569718921d7d4b5b8e22572ff6c76f2596) |
| FreeType（Android、HMOS、Wasm） | [freetype/freetype](https://github.com/freetype/freetype/tree/264b5fbf5b912b39f98d038bf75d39be0a73f21b)，同一 Skia DEPS 固定版本 |

原始 12 份依赖沿用经 xz 重压缩的上游 tar 内容，见[源码镜像](https://github.com/scoop-lang/scoop-ui-support/releases/tag/sources-skia-f326a1e25fc7)。新增依赖使用上游 gzip 归档。所有输入按 [SHA256SUMS](SHA256SUMS) 校验；源码、许可及版权声明均保留。常用许可另置于本目录，随既有发行许可收集流程发布。Darwin 使用所选 macOS SDK 的系统 zlib，不额外编入另一份 zlib。

Android ARM64 使用 NDK r30 内的 Clang、系统 zlib 和 [cpu-features](LICENSE-android-cpufeatures)。启用 Android NDK 字体枚举、fonts.xml 读取、FreeType、WOFF2、ICU 和 Ganesh GLES／EGL。关闭 Skia 的 NDK 图像替代实现，保留与其他平台相同的静态编解码入口。上游 Android 共享源码列表无条件含 Vulkan 分配器，[GLES 补丁](patches/android-gles.patch)在未编译 VMA 时移除该对象，使完整静态库也可直接链接。

iOS 设备和模拟器分别使用 `iphoneos`、`iphonesimulator` SDK。两者的归档均为 arm64 单架构，`patches/ios-arm64.patch` 从上游 iOS arm64 选择中移除额外的 arm64e 切片。两个目标各自链接 SDK 的 zlib、Metal 和 CoreText。

Windows 不依赖外置 `icudtl.dat`；将同一 ICU common 数据通过上游的 C++ 数据生成器编入静态库。`patches/windows-toolchain.patch` 区分 Windows OS 与 MSVC driver 的参数约定，使 Microsoft 和 LLVM-MinGW 分别使用自己的工具链／CRT，并选择内嵌 ICU 数据。补丁同时适配 mingw-w64 为 DirectWrite 重载使用的 `CreateFontFaceReference_`／`GetGlyphImageFormats_` 名称，调用对应的原 COM 接口；MSVC 专用 warning pragma 与内联语法仅在 `_MSC_VER` 下启用，MinGW 使用 Clang 的内联属性。D3D12MemoryAllocator、SPIRV-Cross 及 zlib 按上述 DEPS 固定版本一并静态合并，不从应用程序当前目录查找数据或下载依赖。

各平台从本仓库运行 [Skia 构建脚本](../../scripts/README.md)。

macOS 使用 Ganesh Metal、CPU raster、PathOps、SkParagraph、HarfBuzz、SkUnicode Apple、ICU Bidi、Skia SVG／skresources／Expat 与 PNG／JPEG／WebP 编解码。启用 PDF、zlib 和 HarfBuzz 字体子集。关闭 Graphite／Dawn／Vulkan／GL、工具和其他可选图像编码器。Expat 按上述 DEPS 版本静态构建，不依赖宿主的系统 Expat。`patches/graphics-pathops.patch` 将 PathOps 作为 skia 静态库的直接公共依赖；独立导出路径相交 API，供区域可见性查询使用。需要 Python、GN、Ninja、Xcode 和 Apple Clang；GN 可经 `--gn` 指定已有可执行文件，普通应用不构建工具、不运行依赖同步程序、不联网。

Windows 同一入口将 Metal 换为 Ganesh Direct3D 12，字体使用 DirectWrite；其他启用模块相同。三个完整 Windows target 使用各自的 `--cc`（Microsoft 为 clang-cl，MinGW 为相应 CRT prefix 的 clang），C++ driver 从同一目录选择或通过 `--cxx` 指定。Microsoft 构建在匹配发行配置的 x64 MSVC／Windows SDK 开发环境运行。各 target 使用独立 build-dir，输出仍为目标目录中的 `libscoop_skia.a`，格式为包含对应 COFF 对象的普通 archive。

Linux GNU 同一入口同时启用 Ganesh Vulkan 和 GLES／EGL。Vulkan 使用固定版本的 VulkanMemoryAllocator 与 Skia 自带的 Vulkan 头文件。维护 sysroot 一并安装 `src/gpu/vk/vulkanmemoryallocator/VulkanMemoryAllocatorPriv.h`，保证分配器工厂和静态库来自同一版本。补丁 `patches/vulkan-host-stage.patch` 为 GENERAL 布局的主机写入访问添加对应的源阶段，避免 Vulkan 验证错误 02819。

Linux 字体使用系统 Fontconfig／FreeType，保留相同的段落、ICU、PathOps 和 codec 模块。需要 GN、Ninja、Clang／Clang++、llvm-ar、pkg-config 及这些系统库的开发头文件；`--cc`／`--cxx` 可指定本地 LLVM 工具。输出为 ELF 对象组成的 `libscoop_skia.a`，同时服务 Wayland 和 X11；不会应用 Darwin 部署或 Windows 平台补丁。musl 目标不提供此 GUI 资源。

鸿蒙和两个 Wasm 变体使用内置 FreeType 读取 WOFF2。[Brotli 补丁](patches/brotli-private.patch) 通过 GN 的 `public_defines` 同时重命名解码器内部定义和 FreeType 的引用，使应用可以独立链接 `scoop.compression`。Ninja 给出所选库的传递输入，打包时每个对象路径只加入一次。升级 Brotli 后需重新核实导出名称，兼容性检查会拒绝未隔离的定义、引用和重名对象。

HMOS 使用 `aarch64-unknown-linux-ohos`、OHOS sysroot 与配套的 Scoop LLVM，启用 Ganesh GLES / EGL、静态 FreeType 和 ICU，不依赖 Fontconfig 或 GTK。`--native-sysroot` 指向正式 native 组件的 sysroot；C++ 头来自同一组件的 `llvm/include/libcxx-ohos/include/c++/v1`，开启该 SDK 的实验性 C++20 支持以构建 Skia。GN 内部使用 linux 规则，但 C / C++ / 汇编都使用 OHOS triple 和原生 ELF TLS，archive 由 llvm-ar 合并。macOS / Linux / Windows 使用同一目标 recipe，不随宿主选择 Metal、DirectWrite 或宿主字体库。ICU 的公开头随 HMOS 目标资源安装，供系统字体适配解析 BCP 47。普通应用不联网、不构建 FreeType；FreeType 的原始许可与两个授权选项随 GUI 组件收集。

Darwin ARM64 与 x86_64 分别在独立工作目录构建。CPU 由 `--target` 指定，macOS 最低部署版本默认 15.0，可用 `MACOSX_DEPLOYMENT_TARGET` 覆盖；SDK 默认使用当前 Xcode 的 macosx，也可用 `--sdk` 显式选择。`patches/macos-deployment.patch` 将 Skia 硬编码的 macOS 11 target 改为 GN 参数，让 C++／Objective-C++ 与 C／assembly 使用同一部署版本。没有屏蔽 SDK 可用性错误。

`patches/text-baselines.patch` 修正 SkParagraph 的公共基线与实际绘制坐标差异，并让同一行的 ideographic placeholder 使用计入对象高度前确定的文字基线距离。对象改变行高时仍共用同一参照，不因前一个对象的高度改变后一个对象的基线。补丁在公共文本层生效，Scoop 和 UI 无需移动已排好的对象作补偿；回归归属 graphics.text 的 scoop.test，平台验证范围见 [图形文字规范](https://github.com/scoop-lang/scoop-ui/blob/main/docs/specs/SCOOP-GRAPHICS-TEXT-SPEC.md)。

GN 生成与 Ninja 的 Python 辅助命令都使用启动准备脚本的解释器。`patches/python-command.patch` 将上游归档／复制规则写死的 python3 改为显式参数，避免 Windows PATH 中的旧启动器影响构建；路径按平台 shell 规则引用，不修改用户 PATH 中的工具。

发布一个 `libscoop_skia.a`，合并实际构建的 Skia／SVG／资源／Expat／段落／shaping／Unicode／codec 静态依赖；头文件位于目标资源的 `include/skia`，包含 SVG 公开头文件实际引用的 Skia 内部基础头文件。GUI 组件包同时收集本目录许可，安装后无需额外 sources 包才能取得静态依赖的声明。这些都是普通 Cone native 输入，不进入编译器或 runtime。缓存命中只判断输入更新与输出存在，发生更新后才解包、探测工具和构建。

graphics 绑定使用 `SK_RELEASE`，与预编译的 release Skia 保持相同头文件布局；应用的 Scoop profile 不改变该依赖的 C++ ABI。原生 C++ 标准使用 Cone driver 的 C++20 默认值，公共 Clang warning 选项使用 `-Wmost`，避免 clang-cl 将 `-Wall` 解释为 Microsoft 的全部 warning 等级。

`patches/paragraph-lines.patch` 在固定版本的 SkParagraph 上添加两个非虚入口，按行遍历已布局字形和绘制选中行。字形、源簇、样式和裁剪取自同一份绘制缓存。升级 Skia 时需复核每条前景记录含一个定位字形 run 的约定。常规段落绘制仍走上游入口。

同一份静态归档提供 SkPDF。使用 `SkPDF::JPEG::MetadataWithCallbacks()` 和显式的编码品质可对不透明位图使用 JPEG 压缩。默认品质仍为无损。包外验证见 [文字输出测试](https://github.com/scoop-lang/scoop-ui/blob/main/src/scoop.graphics.text/tests-cones/output)，包含两页不同尺寸、字体回退、连字、组合字符、路径和图像。
