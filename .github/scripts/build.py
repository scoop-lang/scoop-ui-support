"""Use the compiler and GN versions pinned by the release workflow."""

import os
import subprocess
import sys
from pathlib import Path

COMPILER_SCRIPTS = Path("compiler/scripts")
WORK = Path("tmp").resolve()


def skia_options(target):
    sys.path.insert(0, "tools/scripts/registry")
    from build_native import fetch_gn

    options = ["--gn", fetch_gn(WORK), "--jobs", str(os.cpu_count() or 2)]
    if target == "wasm32-unknown-wasmgc":
        return options + (["--webgpu"] if os.environ["COMPONENT"] == "skia-webgpu" else [])
    if "llvm-mingw" in target:
        # Use the same CRT and LLVM-MinGW distribution as the release toolchain.
        sys.path.insert(0, str(COMPILER_SCRIPTS))
        from package_inputs import prepare_mingw

        prefix = prepare_mingw(WORK / "downloads", WORK / "mingw", target.rsplit("-", 1)[-1])
        return [*options, "--cc", prefix / "bin/clang.exe"]
    if target.endswith(("-gnu", "-ohos", "-msvc-ucrt")):
        show = subprocess.check_output(["scoopup", "show"], text=True)
        sdk = Path(
            next(
                line.removeprefix("Root: ")
                for line in show.splitlines()
                if line.startswith("Root: ")
            )
        )
        clang = "clang-cl.exe" if target.endswith("-msvc-ucrt") else "clang"
        options += ["--cc", sdk / "libexec/llvm/bin" / clang]
        if target.endswith("-ohos"):
            options += ["--native-sysroot", sdk / "lib" / target / "native/sysroot"]
    return options


if __name__ == "__main__":
    WORK.mkdir(parents=True, exist_ok=True)
    target = os.environ["TARGET"]
    subprocess.run(
        [
            sys.executable,
            "scripts/build_skia.py",
            "--target",
            target,
            "--build-dir",
            WORK / "skia",
            "--prefix",
            WORK / "prefix",
            *skia_options(target),
        ],
        check=True,
    )
