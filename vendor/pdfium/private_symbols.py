"""Keep the PDFium FreeType and Brotli builds private to the SDK.

These two C libraries have different options than Skia's copies. Generate a
header from an otherwise identical target build, never rewrite symbols in a
finished archive. The probe contains only C translation units, so the C++
runtime, HarfBuzz, ICU, PDFium and extension ABIs cannot be renamed here.
"""

import re
import subprocess
import sys
from pathlib import Path


def names(symbols, apple):
    for line in symbols.splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[1] not in {"T", "D", "B", "R", "S", "C", "G"}:
            continue
        name = fields[0].removeprefix("_") if apple else fields[0]
        if re.fullmatch(r"(?:_kBrotli|[A-Za-z])[A-Za-z0-9_]*", name):
            yield name


def generate(nm, archive, output, platform):
    symbols = subprocess.check_output([nm, "-g", "-P", archive], text=True)
    private = set(names(symbols, platform in ("Darwin", "iOS")))
    if not {"FT_Init_FreeType", "BrotliDecoderCreateInstance"} <= private:
        raise ValueError("nm did not report FreeType and Brotli definitions for this target")
    # Clang applies the assembler labels to C linkage only. Unlike a macro,
    # this also covers FT_MulFix, whose inline macro is undefined in ftcalc.c.
    prefix = "_" if platform in ("Darwin", "iOS") else ""
    contents = "#pragma once\n" + "".join(
        f"#pragma redefine_extname {name} {prefix}scoop_pdfium_private_{name}\n"
        for name in sorted(private)
    )
    path = Path(output)
    if not path.exists() or path.read_text() != contents:
        path.write_text(contents, encoding="ascii")


if __name__ == "__main__":
    generate(*sys.argv[1:])
