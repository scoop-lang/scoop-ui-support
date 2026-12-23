"""Repackage the locked non-V8 PDFium binary SDKs independently of Skia."""

import argparse
import hashlib
import io
import json
import os
import plistlib
import re
import struct
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

from release import ROOT, archive_name
from source import verify

VERSION = "162.0.8230.0"
REVISION = "2be387ab2df44893ceeafda0a692c20c48bad941"
TAG = "chromium/8230"
URL = f"https://github.com/bblanchon/pdfium-binaries/releases/download/{TAG}"
CACHE = ROOT / "downloads/pdfium" / TAG.split("/")[-1]
OUTPUT = ROOT / "dist/pdfium"

# Each upstream binary is a self-contained DSO with the same public C API.
# The Windows SDKs share the x64 DLL. No C++ or CRT objects cross the boundary.
TARGETS = {
    "aarch64-apple-darwin": "mac-arm64",
    "x86_64-apple-darwin": "mac-x64",
    "aarch64-apple-ios": "ios-device-arm64",
    "aarch64-apple-ios-sim": "ios-simulator-arm64",
    "aarch64-unknown-linux-gnu": "linux-arm64",
    "x86_64-unknown-linux-gnu": "linux-x64",
    "x86_64-pc-windows-msvc-ucrt": "win-x64",
    "x86_64-w64-windows-llvm-mingw-ucrt": "win-x64",
    "x86_64-w64-windows-llvm-mingw-msvcrt": "win-x64",
}
LIBRARY = {
    "mac": "lib/libpdfium.dylib",
    "ios": "lib/pdfium.framework/pdfium",
    "linux": "lib/libpdfium.so",
    "win": "bin/pdfium.dll",
}


def lock():
    lines = (ROOT / "vendor/pdfium/SHA256SUMS").read_text(encoding="ascii").splitlines()
    expected = {f"pdfium-{asset}.tgz" for asset in TARGETS.values()}
    result = {name: digest for digest, name in (line.split() for line in lines)}
    if (
        len(lines) != len(expected)
        or result.keys() != expected
        or not all(re.fullmatch("[0-9a-f]{64}", digest) for digest in result.values())
    ):
        raise ValueError("Invalid PDFium input lock")
    return result


def obtain(filename, cache, offline):
    digest = lock()[filename]
    path = cache / filename
    if path.is_file():
        verify(path, digest)
    else:
        if offline:
            raise FileNotFoundError(path)
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            staged = Path(temp) / filename
            subprocess.run(
                ["curl", "-fsSL", "--retry", "4", "-o", staged, f"{URL}/{filename}"],
                check=True,
            )
            verify(staged, digest)
            os.replace(staged, path)
    return path


def identity(target):
    asset = TARGETS[target]
    system = asset.split("-")[0]
    filename = f"pdfium-{asset}.tgz"
    return {
        "schema": 1,
        "component": "pdfium",
        "target": target,
        "pdfium": REVISION,
        "version": VERSION,
        "abi": "pdfium-c",
        "linkage": "framework" if system == "ios" else "shared",
        "library": LIBRARY[system],
        "features": {"agg": True, "skia": False, "v8": False, "xfa": False},
        "upstream": {"url": f"{URL}/{filename}", "sha256": lock()[filename]},
    }


def check_binary(asset, data):
    """Check CPU and ABI on Linux, including the platform of each Apple slice."""
    system, *environment, cpu = asset.split("-")
    if len(data) < 128:
        raise ValueError("Truncated library")
    if system == "linux":
        # ELF64, little endian, ET_DYN, EM_X86_64 or EM_AARCH64.
        valid = data[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<HH", data, 16) == (
            3,
            183 if cpu == "arm64" else 62,
        )
    elif system == "win":
        pe = struct.unpack_from("<I", data, 60)[0]
        valid = (
            data[:2] == b"MZ"
            and data[pe : pe + 6] == b"PE\0\0\x64\x86"
            and pe + 24 <= len(data)
            and struct.unpack_from("<H", data, pe + 22)[0] & 0x2000
        )
    else:
        # Mach-O 64, MH_DYLIB, LC_BUILD_VERSION. Both iOS targets use arm64.
        magic, arch, _, kind, count, size = struct.unpack_from("<6I", data)
        valid = (magic, arch, kind) == (
            0xFEEDFACF,
            0x100000C if cpu == "arm64" else 0x1000007,
            6,
        )
        platform = 1 if system == "mac" else (7 if environment == ["simulator"] else 2)
        position = 32
        found = False
        for _ in range(count):
            if position + 8 > len(data):
                raise ValueError("Truncated Mach-O command")
            cmd, length = struct.unpack_from("<II", data, position)
            if length < 8 or position + length > min(32 + size, len(data)):
                raise ValueError("Invalid Mach-O command")
            if cmd == 0x32 and length >= 24:
                found = struct.unpack_from("<I", data, position + 8)[0] == platform
                break
            position += length
        valid = valid and found
    if not valid:
        raise ValueError(f"Library architecture or platform mismatch for {asset}")


def validate(target, files):
    info = identity(target)
    asset = TARGETS[target]
    system, *environment, cpu = asset.split("-")
    required = [
        "include/pdfium/" + name
        for name in (
            "fpdfview.h",
            "fpdf_text.h",
            "fpdf_doc.h",
            "fpdf_edit.h",
            "fpdf_transformpage.h",
            "fpdf_searchex.h",
            "fpdf_progressive.h",
        )
    ] + [
        "licenses/pdfium/LICENSE",
        "licenses/pdfium/pdfium.txt",
        "licenses/pdfium/agg23.txt",
        "licenses/pdfium/freetype.txt",
        "licenses/pdfium/icu.txt",
        "licenses/pdfium/harfbuzz.txt",
        "build/args.gn",
        "build/VERSION",
        "build/revinfo.json",
        info["library"],
        "support.json",
    ]
    for name in required:
        if not files.get(name):
            raise ValueError(f"Missing SDK file {name}")
    if json.loads(files["support.json"]) != info:
        raise ValueError("Unexpected PDFium SDK identity")
    version = dict(row.split("=") for row in files["build/VERSION"].decode().splitlines())
    if ".".join(version[k] for k in ("MAJOR", "MINOR", "BUILD", "PATCH")) != VERSION or (
        json.loads(files["build/revinfo.json"])["pdfium"]["rev"] != REVISION
    ):
        raise ValueError("Unexpected PDFium source revision")
    options = {
        key.strip(): value.strip()
        for key, value in (
            line.split("=", 1)
            for line in files["build/args.gn"].decode().splitlines()
            if "=" in line
        )
    }
    expected = {
        "target_cpu": json.dumps(cpu),
        "target_os": json.dumps(system),
        "is_debug": "false",
        "pdf_enable_v8": "false",
        "pdf_enable_xfa": "false",
    }
    if environment:
        expected["target_environment"] = json.dumps(environment[0])
    # Locked build_overrides/pdfium.gni defaults to AGG only.
    if any(options.get(k) != v for k, v in expected.items()) or (
        options.get("pdf_use_skia", "false") != "false"
        or options.get("pdf_use_agg", "true") != "true"
    ):
        raise ValueError("Unexpected PDFium build flags")
    check_binary(asset, files[info["library"]])
    if system == "win" and not files.get("lib/pdfium.dll.lib", b"").startswith(b"!<arch>\n"):
        raise ValueError("Missing Windows import library")
    if (
        system == "ios"
        and plistlib.loads(files["lib/pdfium.framework/Info.plist"])["CFBundleExecutable"]
        != "pdfium"
    ):
        raise ValueError("Incorrect iOS framework executable")


def read_files(path):
    # Never extract a vendor tar into the checkout. Only publish selected files.
    files = {}
    with tarfile.open(path) as archive:
        for entry in archive:
            name = entry.name
            if entry.isdir():
                continue
            if (
                not entry.isfile()
                or name in files
                or "\\" in name
                or name.startswith("/")
                or any(part in ("", ".", "..") for part in name.split("/"))
            ):
                raise ValueError(f"Unexpected archive member: {name}")
            files[name] = archive.extractfile(entry).read()
    return files


def package(target, cache=CACHE, output=OUTPUT, offline=False):
    info = identity(target)
    upstream = obtain(f"pdfium-{TARGETS[target]}.tgz", cache, offline)
    files = {"support.json": (json.dumps(info, sort_keys=True, indent=2) + "\n").encode()}
    for name, contents in read_files(upstream).items():
        path = PurePosixPath(name)
        if PurePosixPath("include") in path.parents and path.suffix == ".h":
            files["include/pdfium/" + str(path.relative_to("include"))] = contents
        elif name == "LICENSE" or name.startswith("licenses/"):
            files["licenses/pdfium/" + name.removeprefix("licenses/")] = contents
        elif name in ("args.gn", "revinfo.json", "VERSION"):
            files["build/" + name] = contents
        elif name in (
            info["library"],
            "lib/pdfium.dll.lib",
            "lib/pdfium.framework/Info.plist",
        ):
            files[name] = contents
    for license_file in ROOT.glob("LICENSE-*"):
        files["licenses/" + license_file.name] = license_file.read_bytes()
    validate(target, files)
    output.mkdir(parents=True, exist_ok=True)
    result = output / archive_name("pdfium", target)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        staged = Path(temp) / result.name
        with tarfile.open(staged, "w:xz", preset=3) as archive:
            for name, data in sorted(files.items()):
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                entry.mode = 0o755 if name == info["library"] else 0o644
                archive.addfile(entry, io.BytesIO(data))
        os.replace(staged, result)
    return result


def checksums(output):
    expected = {archive_name("pdfium", target): target for target in TARGETS}
    if {p.name for p in output.glob("*.tar.xz")} != expected.keys():
        raise ValueError("Incomplete or mixed PDFium archive set")
    lines = []
    for name, target in sorted(expected.items()):
        path = output / name
        validate(target, read_files(path))
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        lines.append(f"{digest}  {name}\n")
    (output / "SHA256SUMS").write_text("".join(lines), encoding="ascii", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("pack", "check"))
    parser.add_argument("--target", choices=TARGETS, help="Only package this target")
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if args.operation == "pack":
        for target in [args.target] if args.target else TARGETS:
            print(package(target, args.cache, args.output_dir, args.offline))
    else:
        if args.target:
            parser.error("check verifies the complete release")
        checksums(args.output_dir)
