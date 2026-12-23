"""Build and link one Apple SDK on the shared ARM64 macOS runner."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "tools/scripts/registry")
from build_native import fetch_gn

# Deployment versions come from the actual GN arguments produced by the recipe.
TARGETS = {
    "aarch64-apple-darwin": "arm64",
    "x86_64-apple-darwin": "x86_64",
    "aarch64-apple-ios": "arm64",
    "aarch64-apple-ios-sim": "arm64",
}


def build(target):
    import json

    if os.uname().machine != "arm64":
        raise RuntimeError("Apple SDKs require an ARM64 macOS host")
    arch = TARGETS[target]
    root = Path("tmp").resolve()
    root.mkdir(exist_ok=True)
    gn = root / "gn"
    if not gn.is_file():
        gn = fetch_gn(root)
    # Keep the SDK and shared downloads. Release each target's object tree before
    # starting the next one so all four targets fit on a single hosted runner.
    with tempfile.TemporaryDirectory(dir=root) as work:
        prefix = Path(work) / "prefix"
        subprocess.run(
            [
                sys.executable,
                "scripts/build_skia.py",
                "--target",
                target,
                "--gn",
                gn,
                "--build-dir",
                work,
                "--jobs",
                str(os.cpu_count() or 2),
            ],
            check=True,
        )
        archive = prefix / "libscoop_skia.a"
        actual = subprocess.check_output(["lipo", "-archs", archive], text=True).strip()
        if actual != arch:
            raise ValueError(f"Expected {arch} for {target}, got {actual}")
        lines = (Path(work) / "objects/args.gn").read_text().splitlines()
        flags = json.loads(
            next(line.split(" = ", 1)[1] for line in lines if line.startswith("extra_cflags = "))
        )
        binary = Path(work) / "smoke"
        subprocess.run(
            [
                "clang++",
                *flags,
                "-std=c++20",
                "-DSK_RELEASE",
                "-DSK_GANESH",
                "-fno-rtti",
                "-I",
                prefix / "include/skia",
                "scripts/tests/smoke.cpp",
                archive,
                "-o",
                binary,
                "-Wl,-dead_strip",
                "-framework",
                "Foundation",
                "-framework",
                "CoreGraphics",
                "-framework",
                "CoreText",
                "-framework",
                "CoreFoundation",
                "-framework",
                "Metal",
                "-framework",
                "IOSurface",
                "-lz",
            ],
            check=True,
        )
        if target == "aarch64-apple-darwin":
            subprocess.run([binary], check=True)
        subprocess.run(
            [sys.executable, "scripts/release.py", "pack", "--target", target, "--prefix", prefix],
            check=True,
        )


if __name__ == "__main__":
    build(sys.argv[1])
