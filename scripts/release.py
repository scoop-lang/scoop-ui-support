"""Build matrix, archive layout and release integrity checks for UI support components."""

import argparse
import hashlib
import io
import json
import tarfile
from pathlib import Path

from build_skia import LIBRARY, REVISION
from skia_support import TARGETS

ROOT = Path(__file__).resolve().parents[1]
WASM = "wasm32-unknown-wasmgc"


def matrix(apple=True):
    rows = []
    for name, target in TARGETS.items():
        if target.os == "windows":
            runner = "windows-2025"
        elif target.os in ("darwin", "ios"):
            if not apple:
                continue
            # Both Darwin architectures and iOS cross-compile on Apple Silicon.
            runner = "macos-26"
        elif target.os in ("hmos", "android"):
            # Both OHOS and NDK r30 use Linux x64 cross-compilers.
            runner = "ubuntu-26.04"
        else:
            runner = "ubuntu-26.04-arm" if target.arch == "aarch64" else "ubuntu-26.04"
        # The normal Wasm toolchain must not pull in Dawn. The WebGPU variant
        # supports both WebGL and WebGPU and is used by the registry.
        for component in ("skia", "skia-webgpu") if name == WASM else ("skia",):
            rows.append({"component": component, "target": name, "runner": runner, "os": target.os})
    return rows


def archive_name(component, target):
    return f"{component}-{target}.tar.xz"


def package(component, target, prefix, output):
    if not any(r["component"] == component and r["target"] == target for r in matrix()):
        raise ValueError(f"Unsupported component and target: {component} {target}")
    headers = prefix / "include/skia"
    library = prefix / LIBRARY
    with library.open("rb") as stream:
        if stream.read(8) != b"!<arch>\n" or library.stat().st_size <= 8:
            raise ValueError(f"Invalid static library: {library}")
    for relative in (
        "include/core/SkCanvas.h",
        "include/docs/SkPDFDocument.h",
        "modules/skparagraph/include/Paragraph.h",
        "third_party/externals/harfbuzz/src/hb.h",
        "include/encode/SkWebpEncoder.h",
        "include/codec/SkWebpDecoder.h",
    ):
        if not (headers / relative).is_file():
            raise ValueError(f"Missing public header {relative}")
    if target == WASM:
        config = (headers / "include/config/SkUserConfig.h").read_text()
        if ("#define SK_DAWN 1" in config) != (component == "skia-webgpu"):
            raise ValueError("Wasm variant does not match the installed headers")
    if TARGETS[target].os == "android":
        for name in ("SkFontMgr_android_ndk.h", "SkFontMgr_android.h", "SkFontScanner_FreeType.h"):
            if not (headers / "include/ports" / name).is_file():
                raise ValueError(f"Missing Android font header {name}")
    output.mkdir(parents=True, exist_ok=True)
    path = output / archive_name(component, target)
    with tarfile.open(path, "w:xz", preset=3, dereference=True) as archive:
        archive.add(library, arcname=LIBRARY)
        archive.add(headers, arcname="include/skia")
        for source in sorted((ROOT / "vendor/skia").iterdir()):
            if source.is_file() and source.name != "README.md":
                archive.add(source, arcname="licenses/skia/" + source.name)
        for license_file in sorted(ROOT.glob("LICENSE-*")):
            archive.add(license_file, arcname="licenses/" + license_file.name)
        info = json.dumps({"schema": 1, "component": component, "target": target, "skia": REVISION})

        member = tarfile.TarInfo("support.json")
        member.size = len(info)
        archive.addfile(member, io.BytesIO(info.encode("ascii")))
    print(path)
    return path


def checksums(directory, apple=True):
    expected = {archive_name(r["component"], r["target"]) for r in matrix(apple)}
    actual = {p.name for p in directory.glob("*.tar.xz")}
    if actual != expected:
        raise ValueError(f"Release archive mismatch: {sorted(expected ^ actual)}")
    lines = []
    for name in sorted(expected):
        with (directory / name).open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        lines.append(f"{digest}  {name}\n")
    (directory / "SHA256SUMS").write_text("".join(lines), encoding="ascii", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("matrix", "pack", "check"))
    parser.add_argument("--component", default="skia")
    parser.add_argument("--target", choices=TARGETS)
    parser.add_argument("--prefix", type=Path)
    parser.add_argument("--skip-apple", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    if args.operation == "matrix":
        print(json.dumps({"include": matrix(not args.skip_apple)}))
    elif args.operation == "pack":
        if not args.target or not args.prefix:
            parser.error("pack requires --target and --prefix")
        package(args.component, args.target, args.prefix, args.output_dir)
    else:
        checksums(args.output_dir, not args.skip_apple)
