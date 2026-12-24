"""Compile and package the pinned static PDFium C SDK for Scoop UI targets."""

import argparse
import hashlib
import io
import json
import os
import tarfile
import tempfile
from pathlib import Path

import pdfium_build
from pdfium_build import TARGETS
from pdfium_objects import validate_library
from pdfium_sources import LOCK, VENDOR, lock, prepare, safe_name
from pdfium_symbols import definitions
from release import ROOT, archive_name, matrix
from skia_support import build_lock

VERSION = "162.0.8230.0"
CACHE = ROOT / "downloads/pdfium"
OUTPUT = ROOT / "dist/pdfium"
WORK = ROOT / "tmp/pdfium"

# Ship the relevant licenses beside the library. No metadata is copied
# from the old binary SDK or from a system installation.
LICENSES = {
    "LICENSE": "LICENSE",
    "pdfium.txt": "LICENSE",
    "chromium.txt": "build/LICENSE",
    "abseil.txt": "third_party/abseil-cpp/LICENSE",
    "agg23.txt": "third_party/agg23/copying",
    "brotli.txt": "third_party/brotli/src/LICENSE",
    "dragonbox-Boost.txt": "third_party/dragonbox/src/LICENSE-Boost",
    "dragonbox-Apache2-LLVM.txt": "third_party/dragonbox/src/LICENSE-Apache2-LLVM",
    "fast_float.txt": "third_party/fast_float/src/LICENSE-MIT",
    "freetype.txt": "third_party/freetype/src/docs/FTL.TXT",
    "freetype-license.txt": "third_party/freetype/src/LICENSE.TXT",
    "harfbuzz.txt": "third_party/harfbuzz/src/COPYING",
    "highway.txt": "third_party/highway/src/LICENSE",
    "icu.txt": "third_party/icu/LICENSE",
    "lcms.txt": "third_party/lcms/src/LICENSE",
    "libjpeg_turbo.ijg": "third_party/libjpeg_turbo/README.ijg",
    "libjpeg_turbo.md": "third_party/libjpeg_turbo/LICENSE.md",
    "libopenjpeg.txt": "third_party/libopenjpeg/src/LICENSE",
    "zlib.txt": "third_party/zlib/LICENSE",
}
PUBLIC_HEADERS = (
    "fpdf_annot.h",
    "fpdf_attachment.h",
    "fpdf_catalog.h",
    "fpdf_dataavail.h",
    "fpdf_doc.h",
    "fpdf_edit.h",
    "fpdf_ext.h",
    "fpdf_flatten.h",
    "fpdf_formfill.h",
    "fpdf_fwlevent.h",
    "fpdf_javascript.h",
    "fpdf_ppo.h",
    "fpdf_progressive.h",
    "fpdf_save.h",
    "fpdf_searchex.h",
    "fpdf_signature.h",
    "fpdf_structtree.h",
    "fpdf_sysfontinfo.h",
    "fpdf_text.h",
    "fpdf_thumbnail.h",
    "fpdf_transformpage.h",
    "fpdfview.h",
    "scoop_pdfium.h",
)


def identity(target):
    main = lock()["pdfium"]
    return {
        "schema": 1,
        "component": "pdfium",
        "target": target,
        "pdfium": main["revision"],
        "version": VERSION,
        "abi": "pdfium-c",
        "linkage": "static",
        "library": "lib/" + pdfium_build.library_name(TARGETS[target]),
        "features": {
            "agg": True,
            "freetype": True,
            "brotli": True,
            "skia": False,
            "v8": False,
            "xfa": False,
        },
        "upstream": {
            "url": f"{main['repository']}/+archive/{main['revision']}.tar.gz",
            "tree_sha256": main["sha256"],
        },
    }


def sdk_files(target, source, library):
    info = identity(target)
    files = {
        "support.json": (json.dumps(info, sort_keys=True, indent=2) + "\n").encode(),
        "build/sources.json": LOCK.read_bytes(),
        info["library"]: library.read_bytes(),
    }
    for directory in (source / "public", VENDOR / "extensions"):
        for header in directory.glob("*.h"):
            name = "include/pdfium/" + header.name
            if name in files:
                raise ValueError(f"Duplicate C header: {name}")
            files[name] = header.read_bytes()
    for name, path in LICENSES.items():
        files["licenses/pdfium/" + name] = (source / path).read_bytes()
    for path in ROOT.glob("LICENSE-*"):
        files["licenses/" + path.name] = path.read_bytes()
    return files


def validate(target, files):
    info = identity(target)
    required = [
        "support.json",
        "build/sources.json",
        info["library"],
        "licenses/LICENSE-APACHE",
        "licenses/LICENSE-MIT",
        *("licenses/pdfium/" + name for name in LICENSES),
        *("include/pdfium/" + name for name in PUBLIC_HEADERS),
    ]
    for name in required:
        if not files.get(name):
            raise ValueError(f"Missing SDK file: {name}")
    for name in files.keys() - set(required):
        if not (name.startswith("include/pdfium/") and name.endswith(".h")):
            raise ValueError(f"Unexpected SDK file: {name}")
    if (
        json.loads(files["support.json"]) != info
        or json.loads(files["build/sources.json"]) != lock()
    ):
        raise ValueError("Unexpected PDFium SDK identity or source revisions")
    validate_library(files[info["library"]], TARGETS[target])


def read_package(target, path):
    files = {}
    with tarfile.open(path, "r:xz") as archive:
        for entry in archive:
            name = safe_name(entry.name)
            if name in files or not entry.isfile():
                raise ValueError(f"Unexpected archive member: {name}")
            files[name] = archive.extractfile(entry).read()
    validate(target, files)
    return files


def package(target, source, library, output):
    files = sdk_files(target, source, library)
    validate(target, files)
    output.mkdir(parents=True, exist_ok=True)
    result = output / archive_name("pdfium", target)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        staged = Path(temp) / result.name
        with tarfile.open(staged, "w:xz", preset=3) as archive:
            for name, data in sorted(files.items()):
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                entry.mode = 0o644
                archive.addfile(entry, io.BytesIO(data))
        os.replace(staged, result)
    return result


def check_providers(target, library, skia):
    """An archive member must not have two strong native providers in Scoop."""
    windows = TARGETS[target].os == "windows"

    def providers(path, data):
        path.write_bytes(data)
        defined = set(definitions("llvm-nm", path, windows=windows, no_weak=True))
        if not defined:
            raise ValueError(f"No native definitions in {path.name} for {target}")
        return defined

    with tempfile.TemporaryDirectory() as temp:
        pdfium = providers(Path(temp) / "pdfium.a", library)
        for row in matrix():
            if row["target"] != target:
                continue
            name = archive_name(row["component"], target)
            with tarfile.open(skia / name, "r:xz") as archive:
                graphics = archive.extractfile("libscoop_skia.a").read()
            common = pdfium & providers(Path(temp) / "skia.a", graphics)
            if common:
                raise ValueError(
                    f"{len(common)} ambiguous native providers with {name}: "
                    + ", ".join(sorted(common)[:10])
                )
            print(f"Verified native providers: {name}", flush=True)


def checksums(output, skip_apple=False, skia=None):
    expected = {
        archive_name("pdfium", name): name
        for name, target in TARGETS.items()
        if not skip_apple or target.os not in ("darwin", "ios")
    }
    if expected.keys() != {path.name for path in output.glob("*.tar.xz")}:
        raise ValueError("Incomplete or mixed PDFium archive set")
    lines = []
    for name, target in sorted(expected.items()):
        archive = output / name
        files = read_package(target, archive)
        if skia:
            check_providers(target, files[identity(target)["library"]], skia)
        with archive.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        lines.append(f"{digest}  {name}\n")
    (output / "SHA256SUMS").write_text("".join(lines), encoding="ascii", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    pack = sub.add_parser("pack")
    pack.add_argument("--target", action="append", choices=TARGETS, required=True)
    pack.add_argument("--cc", type=Path)
    pack.add_argument("--native-sysroot", type=Path)
    pack.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    pack.add_argument("--offline", action="store_true")
    pack.add_argument("--smoke", action="store_true")
    check = sub.add_parser("check")
    check.add_argument("--skip-apple", action="store_true")
    check.add_argument("--skia", type=Path, help="Check for strong conflicts with these Skia SDKs")
    args = parser.parse_args()
    if args.command == "check":
        checksums(OUTPUT, args.skip_apple, args.skia)
        return
    WORK.mkdir(parents=True, exist_ok=True)
    with build_lock(WORK / "prepare.lock"):
        source = prepare(CACHE, WORK, args.offline)
    for target in args.target:
        with build_lock(WORK / f"{target}.lock"):
            build = pdfium_build.Build(target, WORK / target, args.jobs)
            library = build.compile(source, args.cc, args.native_sysroot)
            path = package(target, source, library, OUTPUT)
            if args.smoke:
                build.smoke(read_package(target, path))
            print(path, flush=True)


if __name__ == "__main__":
    main()
