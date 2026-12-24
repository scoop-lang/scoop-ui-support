"""Build a single C symbol map for PDFium's codecs and their consumers.

Only codec object files enter the probe. Keep compiler support functions,
C++ names and weak symbols outside the map.
"""

import re
import subprocess
import sys
from pathlib import Path

from pdfium_objects import coff_definitions


def definitions(nm, archive, *, windows=False, no_weak=False):
    if windows:
        yield from coff_definitions(Path(archive).read_bytes())
        return
    # Apple's system nm supports -g -P but not LLVM's --no-weak. Use LLVM
    # for the cross-platform compatibility gate, including Mach-O weak defs.
    options = ["--no-weak"] if no_weak else []
    result = subprocess.run([nm, "-g", "-P", *options, archive], text=True, capture_output=True)
    if result.returncode:
        raise ValueError(f"Cannot inspect {archive}: {result.stderr}")
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[1] in {"T", "D", "B", "R", "S", "G", "A"}:
            yield fields[0]


def names(symbols, apple):
    for symbol in symbols:
        name = symbol.removeprefix("_") if apple else symbol
        if re.fullmatch(r"(?:_kBrotli|_cms|[A-Za-z])[A-Za-z0-9_]*", name):
            yield name


def generate(nm, archive, output, platform):
    apple = platform in ("Darwin", "iOS")
    private = set(names(definitions(nm, archive, windows=platform == "Windows"), apple))
    required = {
        "FT_Init_FreeType",
        "BrotliDecoderCreateInstance",
        "Cr_z_deflate",
        "chromium_jpeg_CreateDecompress",
        "opj_create_decompress",
        "cmsOpenProfileFromMem",
    }
    if missing := required - private:
        raise ValueError(f"Missing codec definitions in target probe: {sorted(missing)}")
    # Clang applies the assembler labels to C linkage only. Unlike a macro,
    # this also covers FT_MulFix, whose inline macro is undefined in ftcalc.c.
    prefix = "_" if apple else ""
    contents = "#pragma once\n" + "".join(
        f"#pragma redefine_extname {name} {prefix}scoop_pdfium_private_{name}\n"
        for name in sorted(private)
    )
    path = Path(output)
    if not path.exists() or path.read_text() != contents:
        path.write_text(contents, encoding="ascii")


if __name__ == "__main__":
    generate(*sys.argv[1:])
