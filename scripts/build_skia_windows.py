"""Windows GN configuration for Skia's D3D12 and DirectWrite backends."""

import os
import shutil
import subprocess
from pathlib import Path

D3D_ALLOCATOR = "169895d529dfce00390a20e69c2f516066fe7a3b"
SPIRV_CROSS = "b8fcf307f1f347089e3c46eb4451d27f32ebc8d3"
PACKAGES = (
    (
        f"D3D12MemoryAllocator-{D3D_ALLOCATOR}",
        f"D3D12MemoryAllocator-{D3D_ALLOCATOR}",
        "third_party/externals/d3d12allocator",
    ),
    (
        f"SPIRV-Cross-{SPIRV_CROSS}",
        f"SPIRV-Cross-{SPIRV_CROSS}",
        "third_party/externals/spirv-cross",
    ),
)
ARCHIVES = ("d3d12allocator", "spirv_cross", "zlib")


def compiler_arch_flag(target):
    return "/clang:" + target.cpu_flag if target.variant == "msvc-ucrt" else target.cpu_flag


def configuration(args, target):
    microsoft = target.variant == "msvc-ucrt"
    architecture_flag = compiler_arch_flag(target)
    compiler = args.cc or ("clang-cl" if microsoft else "clang")
    cc = shutil.which(compiler)
    if cc is None:
        raise ValueError(f"Skia preparation requires the target Clang: {compiler}")
    binary = Path(cc).parent
    ar = binary / "llvm-ar.exe"
    if not ar.is_file():
        raise ValueError(f"Skia preparation requires {ar}")
    options = {
        "target_os": "win",
        "target_cpu": target.gn_cpu,
        "skia_use_metal": False,
        "skia_use_direct3d": True,
        "skia_use_system_zlib": False,
        "skia_use_xps": False,
        "is_mingw": not microsoft,
    }
    if microsoft:
        # Versions come from the active developer environment; upstream toolsets update freely.
        vc = os.environ.get("VCINSTALLDIR")
        sdk = os.environ.get("WINDOWSSDKDIR")
        toolset = os.environ.get("VCTOOLSVERSION", "").strip("\\")
        sdk_version = os.environ.get("WINDOWSSDKVERSION", "").strip("\\")
        if not all((vc, sdk, toolset, sdk_version)):
            raise ValueError("Microsoft Skia preparation requires an MSVC/Windows SDK environment")
        options.update(
            clang_win=binary.parent.as_posix(),
            win_vc=Path(vc).as_posix(),
            win_sdk=Path(sdk).as_posix(),
            win_toolchain_version=toolset,
            win_sdk_version=sdk_version,
            extra_cflags=["/MD", architecture_flag],
        )
        tools = [cc, str(ar)]
    else:
        cxx = shutil.which(args.cxx or str(binary / "clang++.exe"))
        if cxx is None:
            raise ValueError("LLVM-MinGW Skia preparation requires matching clang++")
        options.update(
            cc=Path(cc).as_posix(),
            cxx=Path(cxx).as_posix(),
            ar=ar.as_posix(),
            extra_cflags=[architecture_flag, "-DWIN32_LEAN_AND_MEAN", "-DNOMINMAX"],
        )
        tools = [cc, cxx, str(ar)]
    return options, tools


def combine(target, objects, staged, names, ar):
    microsoft = target.variant == "msvc-ucrt"
    if microsoft:
        prefixed = {"png", "jpeg", "jpeg12", "jpeg16", "webp", "webp_sse41"}
        libraries = [objects / f"{'lib' if name in prefixed else ''}{name}.lib" for name in names]
    else:
        libraries = [objects / f"lib{name}.a" for name in names]
    # qL flattens each input archive; no nested archive members reach final linking.
    staged.unlink(missing_ok=True)
    subprocess.run([ar, "qcL", str(staged), *map(str, libraries)], check=True)
    subprocess.run([ar, "s", str(staged)], check=True)
