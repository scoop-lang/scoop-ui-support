#!/usr/bin/env python3
"""Prepare the fixed Skia and text libraries for a supported GUI target."""

import argparse
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import build_skia_hmos
import build_skia_windows
import skia_support
import source as source_archives
from skia_support import TARGETS, build_lock, metadata, patch_environment, reusable, save_record

ROOT = Path(__file__).resolve().parents[1]
REVISION = "f326a1e25fc736704063922b9ce76b527b1c5efe"
LIBRARY = "libscoop_skia.a"
ZLIB = "646b7f569718921d7d4b5b8e22572ff6c76f2596"
VMA = "VulkanMemoryAllocator-eb744ea7a2b17040121b4bbb4d6f9e8a77e3cae7"
FREETYPE = "264b5fbf5b912b39f98d038bf75d39be0a73f21b"
ZLIB_PACKAGE = (f"zlib-{ZLIB}", "", "third_party/externals/zlib")
FREETYPE_PACKAGE = (
    f"freetype-{FREETYPE}",
    f"freetype-{FREETYPE}",
    "third_party/externals/freetype",
)
BROTLI = "brotli-6d03dfbedda1615c4cba1211f8d81735575209c8"
BROTLI_PACKAGE = (BROTLI, BROTLI, "third_party/externals/brotli")
ICU_HEADERS = "third_party/externals/icu/source/common/unicode"
PACKAGES = (
    (f"skia-{REVISION}", f"skia-{REVISION}", "."),
    (
        "harfbuzz-9cb1fee51069b206effb4736e443b038d230789d",
        "harfbuzz-9cb1fee51069b206effb4736e443b038d230789d",
        "third_party/externals/harfbuzz",
    ),
    (
        "libwebp-845d5476a866141ba35ac133f856fa62f0b7445f",
        "libwebp-845d5476a866141ba35ac133f856fa62f0b7445f",
        "third_party/externals/libwebp",
    ),
    ("wuffs-e3f919ccfe3ef542cfc983a82146070258fb57f8", "", "third_party/externals/wuffs"),
    ("icu-d578f2e8b7bd5938e21cfb6bf15c079e0aa5b738", "", "third_party/externals/icu"),
    (
        "expat-6154446fccefbf3ca644894f598969113b0c7bcd",
        "libexpat-6154446fccefbf3ca644894f598969113b0c7bcd",
        "third_party/externals/expat",
    ),
    (
        "libpng-d5515b5b8be3901aac04e5bd8bd5c89f287bcd33",
        "libpng-d5515b5b8be3901aac04e5bd8bd5c89f287bcd33",
        "third_party/externals/libpng",
    ),
    (
        "libjpeg-turbo-e14cbfaa85529d47f9f55b0f104a579c1061f9ad",
        "",
        "third_party/externals/libjpeg-turbo",
    ),
)
HEADERS = (
    "include",
    "src/core/SkUTF.h",
    "src/core/SkTHash.h",
    "src/core/SkChecksum.h",
    "src/core/SkMathPriv.h",
    "src/core/SkTLazy.h",
    "modules/skcms/skcms.h",
    "modules/skcms/src/skcms_public.h",
    *(
        f"third_party/externals/harfbuzz/src/{name}"
        for name in (
            "hb-blob.h",
            "hb-buffer.h",
            "hb-common.h",
            "hb-deprecated.h",
            "hb-draw.h",
            "hb-face.h",
            "hb-font.h",
            "hb-map.h",
            "hb-ot-color.h",
            "hb-ot-deprecated.h",
            "hb-ot-font.h",
            "hb-ot-layout.h",
            "hb-ot-math.h",
            "hb-ot-meta.h",
            "hb-ot-metrics.h",
            "hb-ot-name.h",
            "hb-ot-shape.h",
            "hb-ot-var.h",
            "hb-ot.h",
            "hb-paint.h",
            "hb-script-list.h",
            "hb-set.h",
            "hb-shape-plan.h",
            "hb-shape.h",
            "hb-style.h",
            "hb-unicode.h",
            "hb-version.h",
            "hb.h",
        )
    ),
    *(
        f"modules/{name}/include"
        for name in ("skparagraph", "skshaper", "skunicode", "svg", "skresources")
    ),
)
OPTIONS = {
    "is_official_build": True,
    "is_debug": False,
    "is_component_build": False,
    "target_os": "mac",
    "skia_enable_tools": False,
    "skia_enable_ganesh": True,
    "skia_enable_graphite": False,
    "skia_use_metal": True,
    "skia_use_gl": False,
    "skia_use_vulkan": False,
    "skia_use_dawn": False,
    "skia_use_partition_alloc": False,
    "skia_use_perfetto": False,
    "skia_enable_pdf": True,
    "skia_use_zlib": True,
    "skia_pdf_subset_harfbuzz": True,
    "skia_enable_svg": True,
    "skia_enable_skottie": False,
    "skia_use_expat": True,
    "skia_use_system_expat": False,
    "skia_use_piex": False,
    "skia_use_dng_sdk": False,
    "skia_use_wuffs": True,
    "skia_use_fontconfig": False,
    "skia_use_freetype": False,
    "skia_use_harfbuzz": True,
    "skia_use_system_harfbuzz": False,
    "skia_use_icu": True,
    "skia_use_system_icu": False,
    "skia_use_libpng_decode": True,
    "skia_use_libpng_encode": True,
    "skia_use_no_png_encode": False,
    "skia_use_system_libpng": False,
    "skia_use_libjpeg_turbo_decode": True,
    "skia_use_libjpeg_turbo_encode": True,
    "skia_use_no_jpeg_encode": False,
    "skia_use_system_libjpeg_turbo": False,
    "skia_use_libwebp_decode": True,
    "skia_use_system_libwebp": False,
    "skia_use_libwebp_encode": True,
    "skia_use_no_webp_encode": False,
    "skia_use_system_zlib": True,
}


def prepare(args):
    vendor = ROOT / "vendor/skia"
    target = TARGETS[args.target]
    windows = target.os == "windows"
    linux = target.os == "linux"
    hmos = target.os == "hmos"
    android = target.os == "android"
    wasm = target.os == "wasm"
    bundled_freetype = hmos or android or wasm
    apple = target.os in ("darwin", "ios")
    platform_patch = {
        "android": "android-gles.patch",
        "darwin": "macos-deployment.patch",
        "ios": "ios-arm64.patch",
        "windows": "windows-toolchain.patch",
        "linux": "vulkan-host-stage.patch",
    }.get(target.os)
    if args.webgpu:
        platform_patch = "wasm-webgpu.patch"
    patches = [
        *([vendor / "patches" / platform_patch] if platform_patch else []),
        vendor / "patches/python-command.patch",
        vendor / "patches/text-baselines.patch",
        vendor / "patches/paragraph-lines.patch",
        vendor / "patches/graphics-pathops.patch",
    ]
    gn_targets = (
        "skia",
        "skparagraph",
        "skshaper",
        "skunicode_core",
        "skunicode_apple" if apple else "skunicode_icu",
        "svg",
        "skresources",
    )
    libraries = (
        *gn_targets,
        "harfbuzz",
        "icu_bidi" if apple else "icu",
        "expat",
        "png",
        "jpeg",
        "jpeg12",
        "jpeg16",
        "skcms",
        "webp",
        "webp_sse41",
    )
    packages = (*PACKAGES, *build_skia_windows.PACKAGES) if windows else PACKAGES
    if windows or wasm:
        packages = (*packages, ZLIB_PACKAGE)
    if wasm:
        libraries = (*libraries, "zlib", "wuffs")
    if bundled_freetype:
        patches.append(vendor / "patches/brotli-private.patch")
        packages = (*packages, FREETYPE_PACKAGE, BROTLI_PACKAGE)
        libraries = (*libraries, "freetype2", "brotli")
    headers_to_stage = (*HEADERS, ICU_HEADERS) if bundled_freetype else HEADERS
    if linux:
        packages = (*packages, (VMA, VMA, "third_party/externals/vulkanmemoryallocator"))
        headers_to_stage = (
            *headers_to_stage,
            "src/gpu/vk/vulkanmemoryallocator/VulkanMemoryAllocatorPriv.h",
        )
    archives = [source_archives.obtain(name, args.download_dir) for name, _, _ in packages]
    sources = [metadata(path) for path in (*archives, *patches)]
    inputs = {
        "sources": sources,
        "scripts": [
            metadata(Path(path).resolve())
            for path in (
                __file__,
                build_skia_windows.__file__,
                build_skia_hmos.__file__,
                skia_support.__file__,
            )
        ],
        "target": args.target,
        "webgpu": args.webgpu,
        "prefix": str(args.prefix),
        "gn": args.gn,
        "python": sys.executable,
        "cc": args.cc,
        "cxx": args.cxx,
        "sdk": args.sdk,
        "native_sysroot": str(args.native_sysroot) if hmos else None,
        "options": OPTIONS,
        "environment": {
            name: os.environ.get(name)
            for name in (
                "PATH",
                "DEVELOPER_DIR",
                "SDKROOT",
                "MACOSX_DEPLOYMENT_TARGET",
                "VCINSTALLDIR",
                "WINDOWSSDKDIR",
                "INCLUDE",
                "LIB",
            )
        },
    }
    if target.os == "ios":
        inputs["environment"]["IPHONEOS_DEPLOYMENT_TARGET"] = os.environ.get(
            "IPHONEOS_DEPLOYMENT_TARGET"
        )
    if android:
        inputs["ndk"] = metadata(args.ndk / "source.properties")
    record = args.build_dir / "inputs.json"
    outputs = [
        args.prefix / LIBRARY,
        *(args.prefix / "include/skia" / path for path in headers_to_stage),
    ]
    if reusable(record, inputs, outputs):
        print(f"Reusing {args.target} Skia {REVISION}: {args.prefix}", flush=True)
        return

    tools = [shutil.which(name) for name in (args.gn, "ninja", "git")]
    if any(tool is None for tool in tools):
        raise ValueError("Skia preparation requires GN, Ninja and Git")
    gn, ninja, git = tools
    if wasm:
        platform_options, platform_tools = wasm_configuration(args)
    elif windows:
        platform_options, platform_tools = build_skia_windows.configuration(args, target)
    elif hmos:
        platform_options, platform_tools = build_skia_hmos.configuration(args, target)
    elif android:
        platform_options, platform_tools = android_configuration(args.ndk, target)
    elif linux:
        platform_options, platform_tools = linux_configuration(args, target)
    else:
        platform_options, platform_tools = apple_configuration(args, target)
    source = args.build_dir / "source"
    source_record = args.build_dir / "source.json"
    if not source_record.exists() or json.loads(source_record.read_text()) != sources:
        if source.exists():
            shutil.rmtree(source)
        for archive, (_, root, destination) in zip(archives, packages, strict=True):
            output = source / destination
            if root:
                with tarfile.open(archive) as package:
                    package.extractall(args.build_dir, filter="data")
                output.parent.mkdir(parents=True, exist_ok=True)
                (args.build_dir / root).rename(output)
            else:
                output.mkdir(parents=True, exist_ok=True)
                with tarfile.open(archive) as package:
                    package.extractall(output, filter="data")
        subprocess.run(
            [git, "apply", *map(str, patches)],
            cwd=source,
            env=patch_environment(source),
            check=True,
        )
        source_record.write_text(json.dumps(sources) + "\n")

    options = dict(OPTIONS, **platform_options, python_executable=Path(sys.executable).as_posix())
    objects = args.build_dir / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    (objects / "args.gn").write_text(
        "".join(f"{name} = {json.dumps(value)}\n" for name, value in options.items())
    )
    subprocess.run(
        [gn, "gen", str(objects), f"--script-executable={sys.executable}"],
        cwd=source,
        check=True,
    )
    subprocess.run([ninja, "-C", str(objects), "-j", str(args.jobs), *gn_targets], check=True)
    staged = args.build_dir / LIBRARY
    if windows:
        build_skia_windows.combine(
            target, objects, staged, (*libraries, *build_skia_windows.ARCHIVES), platform_tools[-1]
        )
    elif bundled_freetype:
        # The bundled font stack shares objects with complete archives. Ask Ninja for
        # their transitive object inputs and archive each path exactly once.
        paths = subprocess.check_output(
            [ninja, "-t", "inputs", *(f"lib{name}.a" for name in libraries)],
            cwd=objects,
            text=True,
        ).splitlines()
        members = sorted({path for path in paths if path.endswith(".o")})
        if not members:
            raise ValueError("No objects for the selected Skia targets")
        response = objects / "skia-objects.rsp"
        response.write_text("\n".join(json.dumps(path) for path in members) + "\n")
        staged.unlink(missing_ok=True)
        subprocess.run(
            [platform_tools[-1], "qcs", staged, "@" + response.name], cwd=objects, check=True
        )
    elif linux:
        staged.unlink(missing_ok=True)
        subprocess.run(
            [
                platform_tools[-1],
                "qcL",
                str(staged),
                *(str(objects / f"lib{name}.a") for name in libraries),
            ],
            check=True,
        )
        subprocess.run([platform_tools[-1], "s", str(staged)], check=True)
    else:
        subprocess.run(
            [
                platform_tools[-1],
                "-static",
                "-o",
                str(staged),
                *(str(objects / f"lib{name}.a") for name in libraries),
            ],
            check=True,
        )
    args.prefix.mkdir(parents=True, exist_ok=True)
    headers = args.prefix / "include/skia"
    for relative in headers_to_stage:
        origin = source / relative
        destination = headers / relative
        if origin.is_dir():
            shutil.copytree(origin, destination, dirs_exist_ok=True)
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origin, destination)
    if wasm:
        # Apply the same public settings as GN to all users of these headers.
        # SkUserConfig is Skia's supported configuration point for embedders.
        path = headers / "include/config/SkUserConfig.h"
        settings = [
            "SK_FORCE_8_BYTE_ALIGNMENT",
            "SK_DISABLE_TRACING",
            "SK_ASSUME_WEBGL",
            "SK_GL",
        ]
        if args.webgpu:
            settings.extend(["SK_GRAPHITE", "SK_DAWN"])
        path.write_text("".join(f"#define {name} 1\n" for name in settings) + path.read_text())
    temporary = args.prefix / (LIBRARY + ".new")
    shutil.copy2(staged, temporary)
    temporary.replace(args.prefix / LIBRARY)
    save_record(record, inputs, objects, tools=[*tools, *platform_tools])
    print(f"Prepared {args.target} Skia {REVISION}: {args.prefix}", flush=True)


def wasm_configuration(args):
    cc = shutil.which(args.cc or "emcc")
    if not cc:
        raise ValueError("Wasm Skia preparation requires an active Emscripten SDK")
    directory = Path(cc).resolve().parent
    cxx = shutil.which(args.cxx or str(directory / "em++"))
    ar = shutil.which(str(directory / "emar"))
    if not cxx or not ar or Path(cxx).resolve().parent != directory:
        raise ValueError("emcc, em++ and emar must belong to the same SDK")
    # The CanvasKit toolchain uses the supplied SDK without fetching another
    # one. Only the static libraries named in gn_targets are built.
    return {
        "target_os": "wasm",
        "target_cpu": "wasm",
        "is_canvaskit": True,
        "skia_wasm_simd": True,
        "skia_emsdk_dir": directory.parent.parent.as_posix(),
        "skia_use_metal": False,
        "skia_use_gl": True,
        "skia_use_webgl": True,
        "skia_enable_graphite": args.webgpu,
        "skia_use_dawn": args.webgpu,
        "skia_use_webgpu": args.webgpu,
        "skia_use_freetype": True,
        "skia_use_system_freetype2": False,
        "skia_use_freetype_woff2": True,
        "skia_enable_fontmgr_custom_directory": False,
        "skia_enable_fontmgr_custom_empty": True,
        "skia_enable_fontmgr_custom_embedded": True,
        "skia_use_system_zlib": False,
        "skia_use_client_icu": False,
        "skia_enable_skshaper": True,
        "skia_enable_skparagraph": True,
        "extra_cflags_c": ["-sSUPPORT_LONGJMP=wasm", "-sWASM_LEGACY_EXCEPTIONS=0"],
        "extra_cflags_cc": [
            "-fwasm-exceptions",
            "-sWASM_LEGACY_EXCEPTIONS=0",
            *(["--use-port=emdawnwebgpu"] if args.webgpu else []),
        ],
    }, [cc, cxx, ar]


def android_configuration(ndk, target):
    host = {"Darwin": "darwin", "Linux": "linux", "Windows": "windows"}[platform.system()]
    tools = ndk / "toolchains/llvm/prebuilt" / (host + "-x86_64") / "bin"
    paths = [shutil.which(str(tools / tool)) for tool in ("clang", "clang++", "llvm-ar")]
    if not all(paths):
        raise ValueError(f"Android Skia requires NDK Clang, clang++ and llvm-ar in {tools}")
    return {
        "target_os": "android",
        "target_cpu": target.gn_cpu,
        "ndk": ndk.as_posix(),
        "ndk_api": 30,
        "skia_use_metal": False,
        "skia_use_gl": True,
        "skia_use_egl": True,
        "skia_gl_standard": "gles",
        "skia_use_freetype": True,
        "skia_use_system_freetype2": False,
        "skia_use_freetype_woff2": True,
        # Keep the same native encoders and decoders as the desktop SDKs.
        "skia_use_ndk_images": False,
        "extra_cflags": [target.cpu_flag, "-fPIC"],
    }, paths


def linux_configuration(args, target):
    cc = shutil.which(args.cc or "clang")
    cxx = shutil.which(args.cxx or (str(Path(cc).with_name("clang++")) if cc else "clang++"))
    ar = shutil.which(str(Path(cc).with_name("llvm-ar"))) if cc else None
    pkg_config = shutil.which("pkg-config")
    if not all((cc, cxx, ar, pkg_config)):
        raise ValueError("Linux Skia preparation requires Clang, clang++, llvm-ar and pkg-config")
    flags = shlex.split(
        subprocess.check_output(
            [pkg_config, "--cflags", "fontconfig", "freetype2", "egl", "glesv2"], text=True
        )
    )
    return {
        "target_os": "linux",
        "target_cpu": target.gn_cpu,
        "cc": cc,
        "cxx": cxx,
        "ar": ar,
        "skia_use_metal": False,
        "skia_use_gl": True,
        "skia_use_egl": True,
        "skia_use_vulkan": True,
        "skia_gl_standard": "gles",
        "skia_use_fontconfig": True,
        "skia_use_freetype": True,
        "skia_use_system_freetype2": True,
        "extra_cflags": [*flags, target.cpu_flag, "-fPIC"],
    }, [cc, cxx, pkg_config, ar]


def apple_configuration(args, target):
    tools = [
        shutil.which(name)
        for name in (args.cc or "/usr/bin/clang", args.cxx or "/usr/bin/clang++", "xcrun")
    ]
    if any(tool is None for tool in tools):
        raise ValueError("Darwin Skia preparation requires Apple Clang and Xcode")
    cc, cxx, xcrun = tools
    arch = {"aarch64": "arm64", "x86_64": "x86_64"}[target.arch]
    if target.os == "ios":
        simulator = target.variant == "simulator"
        sdk_name = "iphonesimulator" if simulator else "iphoneos"
        deployment = os.environ.get("IPHONEOS_DEPLOYMENT_TARGET") or "17.0"
        triple = f"{arch}-apple-ios{deployment}"
        if simulator:
            triple += "-simulator"
        options = {
            "target_os": "ios",
            "ios_min_target": deployment,
            "ios_use_simulator": simulator,
            "skia_ios_use_signing": False,
        }
    else:
        sdk_name = "macosx"
        deployment = os.environ.get("MACOSX_DEPLOYMENT_TARGET") or "15.0"
        triple = f"{arch}-apple-macos{deployment}"
        options = {"mac_min_target": deployment}
    sdk = subprocess.check_output(
        [xcrun, "--sdk", args.sdk or sdk_name, "--show-sdk-path"], text=True
    ).strip()
    libtool = subprocess.check_output([xcrun, "--find", "libtool"], text=True).strip()
    flags = ["-target", triple, "-isysroot", sdk]
    return {
        "target_cpu": target.gn_cpu,
        "skia_use_icu": False,
        "skia_use_apple_unicode": True,
        "cc": cc,
        "cxx": cxx,
        **options,
        "xcode_sysroot": sdk,
        "extra_cflags": [*flags, target.cpu_flag],
        "extra_asmflags": flags,
        "extra_ldflags": flags,
    }, [*tools, libtool]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=tuple(TARGETS), required=True)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--prefix", type=Path, help="install directory (default: BUILD_DIR/prefix)")
    parser.add_argument(
        "--download-dir",
        type=Path,
        default=os.environ.get("SCOOP_DOWNLOAD_DIR", ROOT / "downloads"),
    )
    parser.add_argument("--gn", default="gn")
    parser.add_argument(
        "--webgpu", action="store_true", help="build Graphite with the Wasm SDK's emdawnwebgpu port"
    )
    parser.add_argument("--cc")
    parser.add_argument("--cxx")
    parser.add_argument("--sdk", help="override the Apple SDK selected by the target")
    parser.add_argument("--native-sysroot", type=Path, help="OHOS native SDK sysroot")
    parser.add_argument("--ndk", type=Path, help="Android NDK root (default: ANDROID_NDK_HOME)")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 1, 6))
    args = parser.parse_args()
    target = TARGETS[args.target]
    args.build_dir = args.build_dir.resolve()
    args.prefix = (args.prefix or args.build_dir / "prefix").resolve()
    if args.webgpu and target.os != "wasm":
        parser.error("--webgpu requires the Wasm GC target")
    if args.ndk and target.os != "android":
        parser.error("--ndk requires the Android target")
    if target.os == "android":
        if args.cc or args.cxx or args.native_sysroot or args.sdk:
            parser.error("the Android toolchain uses the compiler and sysroot from --ndk")
        ndk = args.ndk or os.environ.get("ANDROID_NDK_HOME")
        if not ndk or not (Path(ndk) / "source.properties").is_file():
            parser.error("set --ndk or ANDROID_NDK_HOME to an Android NDK directory")
        args.ndk = Path(ndk).resolve()
    elif target.os == "wasm":
        if args.native_sysroot or args.sdk:
            parser.error("the Wasm toolchain uses the Emscripten sysroot")
    elif target.os == "hmos":
        args.native_sysroot = (args.native_sysroot or args.prefix / "native/sysroot").resolve()
        if not args.cc:
            prefix = os.environ.get("LLVM_SYS_221_PREFIX")
            compiler = "clang.exe" if os.name == "nt" else "clang"
            args.cc = str(Path(prefix) / "bin" / compiler) if prefix else compiler
        if args.sdk is not None:
            parser.error("HMOS uses --native-sysroot rather than an Apple --sdk")
    else:
        if args.native_sysroot is not None:
            parser.error("--native-sysroot requires the HMOS target")
        host = {"darwin": "Darwin", "ios": "Darwin", "windows": "Windows", "linux": "Linux"}[
            target.os
        ]
        if platform.system() != host:
            parser.error(f"prepare {args.target} Skia resources on a {host} host")
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    args.build_dir.mkdir(parents=True, exist_ok=True)
    with build_lock(args.build_dir / "build.lock"):
        prepare(args)


if __name__ == "__main__":
    main()
