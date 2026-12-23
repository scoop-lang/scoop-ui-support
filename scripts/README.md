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
| HarmonyOS | 使用 `--target aarch64-unknown-linux-ohos`，通过 `--cc` 和 `--native-sysroot` 指定配套 LLVM 22 与 OHOS sysroot。独立的 [HarmonyOS 实验脚本](https://github.com/scoop-lang/scoop-ui/blob/main/spikes/harmonyos/ui/build_skia.py) 接受原有的 `--sdk-root` 参数。 |
| Wasm GC | 激活 Emscripten SDK 后使用 `--target wasm32-unknown-wasmgc`。默认支持 WebGL 2，添加 `--webgpu` 可同时构建 Graphite 和 Dawn 的 WebGPU 支持，需要 Emscripten 的 emdawnwebgpu 端口。 |

## Wasm WebGPU

激活 Emscripten 7.0.5 后可同时构建 WebGL 2 和 WebGPU。首次使用时 Emscripten 可能会下载 emdawnwebgpu 端口。

```sh
target=wasm32-unknown-wasmgc
python3 scripts/build_skia.py --target "$target" --webgpu --build-dir "target/skia/$target"
```

将这组库和配套头文件用于本地 sysroot 时，在上面的命令中加上 `--prefix "$SCOOP_SYSROOT/lib/$target"`。应用端的链接参数和渲染选择见 [Surface 的 WebGPU 说明](https://github.com/scoop-lang/scoop-ui/blob/main/src/scoop.surface/README.md#选择-webgpu)。

## 验证

在仓库根运行 `python3 -m unittest discover -s scripts/tests` 可检查各目标的配置和命令行参数。测试无需安装各平台 SDK。

## PDFium

使用 Python 3.11 及以上版本。首次打包从[固定来源](../vendor/pdfium/README.md)下载对应的 SDK，命中缓存仍核对 SHA-256。单目标开发使用 `--target`，离线执行加 `--offline`。完整发布在独立的 `dist/pdfium/` 中准备所有九个目标。

```sh
python3 scripts/pdfium.py pack --target aarch64-apple-darwin
python3 scripts/pdfium.py pack
python3 scripts/pdfium.py check
```

在 Apple Silicon 上验证两种 macOS 架构。运行 Intel 测试需要本机具备 x86_64 运行环境。

```sh
for target in aarch64-apple-darwin x86_64-apple-darwin; do
  sdk="$PWD/tmp/check-$target"
  mkdir -p "$sdk"
  tar -xJf "dist/pdfium/pdfium-$target.tar.xz" -C "$sdk"
  case "$target" in
    aarch64-*) cpu=arm64 ;;
    x86_64-*) cpu=x86_64 ;;
  esac
  clang -arch "$cpu" -std=c11 -I"$sdk/include/pdfium" scripts/tests/pdfium_smoke.c \
    -L"$sdk/lib" -lpdfium -Wl,-rpath,"$sdk/lib" -o "$sdk/check"
  "$sdk/check"
done
```

iOS 使用对应的 Xcode SDK 验证 framework 链接，并在真实应用中另行验证签名和运行。

```sh
for target in aarch64-apple-ios aarch64-apple-ios-sim; do
  sdk="$PWD/tmp/check-$target"
  mkdir -p "$sdk"
  tar -xJf "dist/pdfium/pdfium-$target.tar.xz" -C "$sdk"
  case "$target" in
    *-sim) platform=iphonesimulator; triple=arm64-apple-ios17.0-simulator ;;
    *) platform=iphoneos; triple=arm64-apple-ios17.0 ;;
  esac
  xcrun --sdk "$platform" clang -target "$triple" -std=c11 -I"$sdk/include/pdfium" \
    scripts/tests/pdfium_smoke.c -F"$sdk/lib" -framework pdfium -o "$sdk/check"
done
```

[PDFium SDKs](../.github/workflows/pdfium.yml) 在 PR 和 main 上按改动路径执行。主线通过后使用 `gh workflow run pdfium.yml --ref main -f version=v0.2.0` 一类的命令发布新版本。省略版本只验证。该工作流只上传 PDFium 归档与独立的 `SHA256SUMS`，不移动已有 Skia 版本和 Latest 标记。后续请指定未使用的新标签。
