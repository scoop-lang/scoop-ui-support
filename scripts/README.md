# 构建 Skia

在 `scoop-ui-support` 根目录运行 [build_skia.py](build_skia.py)。只需本仓库中的 [vendor/skia](../vendor/skia/README.md)、Python 3.12 或更新版本、Git、GN、Ninja 和对应平台的编译工具。无需检出 Scoop 工具链源码或安装 Scoop SDK。脚本按目标下载并校验固定源码，缓存位于 `--download-dir` 或 `SCOOP_DOWNLOAD_DIR` 指定的目录，默认使用本仓库的 `downloads/`。随后解包，使用本地补丁，按目标编译并合并静态库。

## Linux GNU

在对应架构的 Linux 主机上准备 Clang、Clang++、llvm-ar、pkg-config 以及 Fontconfig、FreeType、EGL、GLES 和 zlib 的开发包。以下示例在 x86-64 上同时构建 Ganesh Vulkan 和 GLES。

```sh
target=x86_64-unknown-linux-gnu
python3 scripts/build_skia.py --target "$target" --build-dir "target/skia/$target"
```

默认生成 `target/skia/$target/prefix/libscoop_skia.a` 和 `target/skia/$target/prefix/include/skia/`。传入 `--prefix <目录>` 可以改用指定的安装目录，脚本会更新其中的同名库和头文件。VulkanMemoryAllocator、Vulkan 头和 Skia 来自配套归档。窗口后端的选择和回退条件见 [Surface 规范](https://github.com/scoop-lang/scoop-ui/blob/main/docs/specs/SCOOP-SURFACE-SPEC.md)。

## 目标和工具

用 `python3 scripts/build_skia.py --help` 查看目标和参数。每个目标单独使用一个 `--build-dir`。输入未变且输出齐全时会复用产物。`--gn`、`--cc` 和 `--cxx` 可指定工具路径，`--jobs` 控制并行度。

| 平台 | 配置 |
| --- | --- |
| Linux GNU | 支持 x86-64 和 AArch64。使用配套的 Clang 和 llvm-ar，可传入 `--cc /usr/lib/llvm-22/bin/clang`。 |
| macOS 和 iOS | 在安装 Xcode 的 macOS 主机上运行。`--target` 区分架构、真机和模拟器，`--sdk` 可覆盖默认 SDK。部署版本由 `MACOSX_DEPLOYMENT_TARGET` 和 `IPHONEOS_DEPLOYMENT_TARGET` 指定，默认分别为 15.0 和 17.0。 |
| Windows | Microsoft UCRT 目标在配置好 MSVC 和 Windows SDK 的 x64 环境中使用 clang-cl。两个 LLVM-MinGW 目标用 `--cc` 指定对应 CRT 的 clang。 |
| Android | 使用 `--target aarch64-linux-android`，指定 `--ndk` 或设置 `ANDROID_NDK_HOME`。固定 API 30，使用 NDK r30 的 Clang 和 llvm-ar。 |
| HarmonyOS | 使用 `--target aarch64-unknown-linux-ohos`，通过 `--cc` 和 `--native-sysroot` 指定配套的 Scoop LLVM 与 OHOS sysroot。独立的 [HarmonyOS 实验脚本](https://github.com/scoop-lang/scoop-ui/blob/main/spikes/harmonyos/ui/build_skia.py) 接受原有的 `--sdk-root` 参数。 |
| Wasm GC | 激活 Emscripten SDK 后使用 `--target wasm32-unknown-wasmgc`。默认支持 WebGL 2，添加 `--webgpu` 可同时构建 Graphite 和 Dawn 的 WebGPU 支持，需要 Emscripten 的 emdawnwebgpu 端口。 |

## Android ARM64

[NDK r30](https://developer.android.com/ndk/downloads) 的版本号为 `30.0.16248370`。macOS 使用 NDK 目录下的 `toolchains/llvm/prebuilt/darwin-x86_64`，Linux x64 主机改用 `linux-x86_64`。以下命令假设已连接一台 API 30 及以上的 ARM64 设备或模拟器。

```sh
target=aarch64-linux-android
export ANDROID_NDK_HOME="$ANDROID_HOME/ndk/30.0.16248370"
bin="$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/darwin-x86_64/bin"
prefix="target/skia/$target/prefix"
python3 scripts/build_skia.py --target "$target" --build-dir "target/skia/$target"
python3 scripts/release.py pack --target "$target" --prefix "$prefix"
"$bin/clang++" --target=aarch64-linux-android30 -std=c++20 -DSK_RELEASE -DSK_GANESH \
  -static-libstdc++ -fno-rtti -I"$prefix/include/skia" scripts/tests/smoke.cpp \
  -Wl,--whole-archive "$prefix/libscoop_skia.a" -Wl,--no-whole-archive \
  -landroid -llog -lEGL -lGLESv2 -lz -lm -ldl -o "target/skia/$target/smoke"
adb push "target/skia/$target/smoke" /data/local/tmp/scoop-skia-smoke
adb shell /data/local/tmp/scoop-skia-smoke
```

[原生测试](tests/smoke.cpp)覆盖 Android 字体枚举、FreeType 的 WOFF2 解码、ICU、HarfBuzz、PNG／JPEG／WebP 往返、SkPDF 输出，以及在 EGL 离屏表面上通过 Ganesh GLES 绘制后读回像素。CI 从压缩包取出 SDK 交叉链接这一程序，另检查私有 Brotli 引用与归档重复定义。若已有本地 `scoop.compression` 的 Android 静态库目录，可运行 `python3 .github/scripts/check_woff2.py "$target" "$prefix/libscoop_skia.a" "$compression" "$bin/llvm-ar" "$bin/llvm-nm"` 比对两组库。设备测试需要可用的 GLES 上下文。

在 main 上运行 `gh workflow run release.yml --ref main -f version=v0.1.2 -f android_only=true` 时，工作流使用 x86_64 Linux 为 Android 构建，在[锁定的 v0.1.1 摘要](../vendor/skia-v0.1.1.sha256)下复用其余十二份 SDK，汇总校验十三份归档。此模式和本次 PR 的增量验证只适用于该批原生输入。修改其他平台或共享依赖后使用完整矩阵。

## Wasm WebGPU

激活 Emscripten 7.0.5 后可同时构建 WebGL 2 和 WebGPU。首次使用时 Emscripten 可能会下载 emdawnwebgpu 端口。

```sh
target=wasm32-unknown-wasmgc
python3 scripts/build_skia.py --target "$target" --webgpu --build-dir "target/skia/$target"
```

将这组库和配套头文件用于本地 sysroot 时，在上面的命令中加上 `--prefix "$SCOOP_SYSROOT/lib/$target"`。应用端的链接参数和渲染选择见 [Surface 的 WebGPU 说明](https://github.com/scoop-lang/scoop-ui/blob/main/src/scoop.surface/README.md#选择-webgpu)。

## 验证

在仓库根运行 `python3 -m unittest discover -s scripts/tests` 可检查各目标的配置和命令行参数。测试无需安装各平台 SDK。

[WOFF2 检查](../.github/scripts/check_woff2.py) 在鸿蒙和两个 Wasm 构建中比对真实的 `scoop.compression 0.1.4`。它先核对注册表原生包的 SHA-256，再检查归档对象和强符号是否唯一，检查 FreeType 对私有 Brotli 的引用是否可解析。示例同时链接公开解码器及 Skia 的私有版本。Wasm 在 Node 中实际解码 WOFF2，鸿蒙执行禁止未解析符号的交叉链接。

## PDFium

构建需要 Python 3.11 以上、Clang、CMake 3.24 以上和 Ninja。第一次运行从[已锁定的 Gitiles 上游](../vendor/pdfium/sources.json)下载源文件，缓存到 `downloads/pdfium`。再次执行可加 `--offline`。构建产物放入 `dist/pdfium/`。

```sh
python3 scripts/pdfium.py pack --target aarch64-apple-darwin --smoke
python3 scripts/pdfium.py pack --offline --smoke \
  --target x86_64-apple-darwin --target aarch64-apple-ios --target aarch64-apple-ios-sim
```

`--smoke` 从压缩包取出头文件和库，强制链接全部成员，检查架构、平台和归档类型。在本机平台及 Node 中运行文档打开、选字、像素、导入和签名域检查。iOS、非本机 macOS 和鸿蒙使用交叉链接检查。编译并行度由 `--jobs` 设置。

Linux GNU 对应架构使用 `--cc /path/to/clang`。鸿蒙还要提供 `--native-sysroot /path/to/native/sysroot`。Windows MSVC 在开发者环境下指定 `clang-cl.exe`，LLVM-MinGW 的两个目标分别指定相应工具链的 `clang.exe`。Wasm 先激活与 Scoop UI 一致的 Emscripten SDK。实际参数见 [CI 入口](pdfium_ci.py)。

Android ARM64 使用 NDK r30，设置 `ANDROID_NDK_HOME` 后执行以下命令。构建使用 `arm64-v8a`、API 30 和静态 libc++。原生验证程序强制链接安装包的每个对象，设备端会检查系统字体映射、内存文档、文本、渲染、导入与签名字段。

```sh
target=aarch64-linux-android
export ANDROID_NDK_HOME="$ANDROID_HOME/ndk/30.0.16248370"
python3 scripts/pdfium.py pack --target "$target" --smoke
adb push "tmp/pdfium/$target/pdfium_check" /data/local/tmp/pdfium_check
adb shell 'chmod 755 /data/local/tmp/pdfium_check && /data/local/tmp/pdfium_check'
adb shell rm -f /data/local/tmp/pdfium_check
```

完整目录执行 `python3 scripts/pdfium.py check --skia downloads/skia`，核验全部 12 个目标并和正式 Skia 做强符号交集检查，成功后生成 `SHA256SUMS`。需要在 PATH 中提供 `llvm-nm`，并将[锁定的 Skia v0.1.2 归档](../vendor/pdfium/skia-v0.1.2.sha256)放入 `downloads/skia/`。

PDFium v0.3.2 只新增 Android。对应构建输入与本次审查的版本一致时，PR 和 main 在 Linux 上构建新目标，按[固定摘要](../vendor/pdfium/pdfium-v0.3.1.sha256)复用 v0.3.1 的 11 个原始归档，并检查全部 12 个 SDK。main 的 PDFium SDKs 成功后，使用以下命令复用该提交的完整产物。发布再次核验所有 SDK，无需 macOS 运行器。

```sh
gh workflow run pdfium.yml --ref main -f version=v0.3.2 -f reuse_run="$MAIN_RUN_ID"
```

原生输入变化后，普通 PR 和 main 恢复构建 Linux、Android、鸿蒙、Wasm 和三种 Windows 配置。完整发布时设置新版本号并省略 `reuse_run`，四个 Apple 目标共用一个 ARM64 作业。要强制完整验证，可传入 `-f apple=true` 并留空版本。仅当主线构建不包含 Apple 产物且已确认兼容时，才可用 `reuse_run` 复用[原 Apple 包](../vendor/pdfium/apple-v0.3.0.sha256)。独立工作流只上传 PDFium 归档与校验文件，保留已有 Skia 发行版和 Latest 标记。
