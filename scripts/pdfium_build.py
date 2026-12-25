"""Drive CMake with the same target compilers, CRTs and SDKs as Skia."""

import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from pdfium_sources import VENDOR
from skia_support import TARGETS


def library_name(target):
    return "scoop_pdfium.lib" if target.variant == "msvc-ucrt" else "libscoop_pdfium.a"


def executable(name):
    path = shutil.which(name)
    if not path:
        raise FileNotFoundError(f"Required tool not found: {name}")
    # Preserve clang++ / clang-cl symlink names, which determine the driver.
    return Path(path).absolute()


def compiler_options(name, cc, sysroot):
    target = TARGETS[name]
    if target.os in ("darwin", "ios"):
        ios = target.os == "ios"
        sdk = "iphonesimulator" if target.variant == "simulator" else "iphoneos"
        arch = "arm64" if target.arch == "aarch64" else "x86_64"
        return {
            **({"CMAKE_SYSTEM_NAME": "iOS"} if ios else {}),
            "CMAKE_OSX_ARCHITECTURES": arch,
            "CMAKE_OSX_SYSROOT": sdk if ios else "macosx",
            "CMAKE_OSX_DEPLOYMENT_TARGET": (
                os.environ.get("IPHONEOS_DEPLOYMENT_TARGET", "17.0")
                if ios
                else os.environ.get("MACOSX_DEPLOYMENT_TARGET", "15.0")
            ),
            "CMAKE_NM": executable("nm"),
        }
    if target.os == "android":
        ndk = os.environ.get("ANDROID_NDK_HOME")
        if not ndk:
            raise ValueError("Android requires ANDROID_NDK_HOME pointing to the Android NDK")
        toolchain = Path(ndk).absolute() / "build/cmake/android.toolchain.cmake"
        if not toolchain.is_file():
            raise FileNotFoundError(toolchain)
        return {
            "CMAKE_TOOLCHAIN_FILE": toolchain,
            "ANDROID_ABI": "arm64-v8a",
            "ANDROID_PLATFORM": "android-30",
            "ANDROID_STL": "c++_static",
        }
    if target.os == "wasm":
        # Use emcmake's own compilers/toolchain file. The built-in llvm-nm is
        # often outside PATH, including when emsdk is installed by CI.
        return {"CMAKE_NM": executable("emnm")}
    microsoft = target.variant == "msvc-ucrt"
    compiler = executable(cc or ("clang-cl" if microsoft else "clang"))
    suffix = ".exe" if os.name == "nt" else ""
    nm = compiler.with_name("llvm-nm" + suffix)
    cxx = compiler if microsoft else compiler.with_name("clang++" + suffix)
    options = {
        "CMAKE_C_COMPILER": compiler,
        "CMAKE_CXX_COMPILER": executable(cxx),
        "CMAKE_NM": executable(nm if nm.is_file() else "llvm-nm"),
    }
    if microsoft:
        return options
    flags = target.cpu_flag
    cxx_flags = ""
    if target.os == "hmos":
        if not sysroot or not sysroot.is_dir():
            raise ValueError("OHOS requires --native-sysroot pointing to native/sysroot")
        native = sysroot.absolute().parent
        options.update(
            {
                "CMAKE_SYSTEM_NAME": "Linux",
                "CMAKE_SYSTEM_PROCESSOR": target.arch,
                "CMAKE_C_COMPILER_TARGET": name,
                "CMAKE_CXX_COMPILER_TARGET": name,
                "CMAKE_SYSROOT": sysroot.absolute(),
                "CMAKE_AR": compiler.with_name("llvm-ar" + suffix),
                "CMAKE_RANLIB": compiler.with_name("llvm-ranlib" + suffix),
                "OHOS_NATIVE": native,
            }
        )
        flags += " -fno-emulated-tls -D_LIBCPP_ENABLE_EXPERIMENTAL"
        headers = native / "llvm/include/libcxx-ohos/include/c++/v1"
        cxx_flags = f' -nostdinc++ -isystem "{headers.as_posix()}"'
    return {**options, "CMAKE_C_FLAGS": flags, "CMAKE_CXX_FLAGS": flags + cxx_flags}


@dataclass(frozen=True)
class Build:
    target: str
    work: Path
    jobs: int

    def ninja(self, goal):
        subprocess.run(
            ["cmake", "--build", self.work, "--parallel", str(self.jobs), "--target", goal],
            check=True,
        )

    def compile(self, source, compiler, sysroot):
        wasm = TARGETS[self.target].os == "wasm"
        options = {
            "PDFIUM_SOURCE": source,
            "SCOOP_PYTHON": Path(sys.executable),
            "CMAKE_BUILD_TYPE": "Release",
            "CMAKE_TRY_COMPILE_TARGET_TYPE": "STATIC_LIBRARY",
            **compiler_options(self.target, compiler, sysroot),
        }
        flags = [
            f"-D{key}={value.as_posix() if isinstance(value, Path) else value}"
            for key, value in options.items()
        ]
        subprocess.run(
            [
                *(["emcmake"] if wasm else []),
                "cmake",
                "-S",
                VENDOR,
                "-B",
                self.work,
                "-G",
                "Ninja",
                *flags,
            ],
            check=True,
        )
        self.ninja("scoop_pdfium")
        return self.work / library_name(TARGETS[self.target])

    def smoke(self, files):
        for name, data in files.items():
            destination = self.work / "sdk" / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        self.ninja("pdfium_check")
        target = TARGETS[self.target]
        if target.os == "wasm":
            subprocess.run(["node", self.work / "pdfium_check.js"], check=True)
        elif target.os == "windows":
            subprocess.run([self.work / "pdfium_check.exe"], check=True)
        elif target.os == "linux" or (
            target.os == "darwin" and target.gn_cpu == platform.machine().replace("x86_64", "x64")
        ):
            subprocess.run([self.work / "pdfium_check"], check=True)
