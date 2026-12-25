"""CI entry points for the PDFium matrix. Keep compiler discovery out of YAML."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pdfium
from release import matrix

# Only Android changed for v0.3.2. Any change to these reviewed inputs
# returns PR and main builds to the full non-Apple matrix.
ANDROID_RECIPE = "0e5e3f5eae3472498162c4a57a511cde6062a428324d55a99d3e04d8545f6562"


def native_recipe(ref="HEAD"):
    inputs = subprocess.check_output(
        [
            "git",
            "ls-tree",
            "-r",
            ref,
            "--",
            "vendor/pdfium",
            "scripts/pdfium.py",
            "scripts/pdfium_build.py",
            "scripts/pdfium_objects.py",
            "scripts/pdfium_sources.py",
            "scripts/pdfium_symbols.py",
            "scripts/release.py",
            "scripts/skia_support.py",
            "LICENSE-APACHE",
            "LICENSE-MIT",
        ]
    )
    return hashlib.sha256(inputs).hexdigest()


def plan():
    # One source download on Linux. Every builder independently verifies the
    # locked tree digests, even when using a restored artifact.
    pdfium.prepare(pdfium.CACHE, pdfium.WORK, offline=False)
    android_only = os.environ.get("REBUILD_APPLE") != "true" and native_recipe() == ANDROID_RECIPE
    rows = [
        r
        for r in matrix(apple=False)
        if r["component"] == "skia" and (not android_only or r["os"] == "android")
    ]
    print("android_only=" + str(android_only).lower())
    print("matrix=" + json.dumps({"include": rows}))


def compiler_flags(target):
    spec = pdfium.TARGETS[target]
    if spec.variant.startswith("mingw-"):
        sys.path.insert(0, str(Path("compiler/scripts").resolve()))
        from package_inputs import prepare_mingw

        prefix = prepare_mingw(Path("tmp/downloads"), Path("tmp/mingw"), spec.variant[6:])
        return ["--cc", prefix / "bin/clang.exe"]
    if spec.os in ("wasm", "android"):
        return []
    info = subprocess.check_output(["scoopup", "show"], text=True)
    root = Path(next(line[6:] for line in info.splitlines() if line.startswith("Root: ")))
    cc = "clang-cl.exe" if spec.os == "windows" else "clang"
    flags = ["--cc", root / "libexec/llvm/bin" / cc]
    if spec.os == "hmos":
        flags.extend(["--native-sysroot", root / "lib" / target / "native/sysroot"])
    return flags


def build(target):
    command = [sys.executable, "scripts/pdfium.py", "pack", "--offline", "--smoke"]
    if target == "apple":
        for name, spec in pdfium.TARGETS.items():
            if spec.os in ("darwin", "ios"):
                command.extend(["--target", name])
    else:
        command.extend(["--target", target, *compiler_flags(target)])
    subprocess.run(command, check=True)


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        plan()
    else:
        build(os.environ["TARGET"])
