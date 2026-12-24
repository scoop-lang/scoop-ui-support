"""Check a bundled WOFF2 decoder against the installed scoop.compression ABI."""

import hashlib
import subprocess
import sys
from collections import Counter
from pathlib import Path

# Registry release used by the combined PDF reader, writer and network stack.
COMPRESSION = "https://registry.scoop-lang.org/archives/scoop/scoop.compression/0.1.4"
CHECKSUMS = {
    "aarch64-unknown-linux-ohos": "39ebed2b6a6fdd03f2781d486bd1293b4f3e358dae23244610caf22826b990b1",
    "wasm32-unknown-wasmgc": "444b2056feec81cfcfa4424ded4cafd9587ef3ab716a135b505cea3dde63a1e0",
}
PREFIX = "scoop_skia_private_"
STRONG = {"T", "D", "B", "R", "S", "G", "A"}


def compression(target, directory):
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / "pkg.tar.zst"
    if not archive.exists():
        subprocess.run(
            ["curl", "-fsSL", "--retry", "4", "-o", archive, f"{COMPRESSION}/{target}.tar.zst"],
            check=True,
        )
    if hashlib.sha256(archive.read_bytes()).hexdigest() != CHECKSUMS[target]:
        raise ValueError(f"Invalid compression package for {target}")
    subprocess.run(["tar", "-xf", archive, "-C", directory, "--strip-components=3"], check=True)
    libraries = list(directory.glob("*.a"))
    if not libraries:
        raise ValueError(f"No native compression libraries for {target}")
    return libraries


def symbols(nm, archive):
    # Both targets use LLVM objects. Retain undefined references as well as
    # strong definitions so an accidental binding to the public copy fails.
    result = subprocess.run(
        [nm, "-A", "-g", "-P", "--no-weak", archive], capture_output=True, text=True
    )
    if result.returncode:
        raise ValueError(f"Cannot inspect {archive}: {result.stderr}")
    for line in result.stdout.splitlines():
        member, name, kind, *_ = line.rsplit(maxsplit=4)
        yield member, name, kind


def check(archive, dependencies, ar, nm):
    members = subprocess.check_output([ar, "t", archive], text=True).splitlines()
    if not members or len(members) != len(set(members)):
        raise ValueError("Empty Skia archive or duplicate object members")
    public = {name for lib in dependencies for _, name, kind in symbols(nm, lib) if kind in STRONG}
    if dependencies and "BrotliDecoderCreateInstance" not in public:
        raise ValueError("Missing scoop.compression Brotli decoder")
    defined, required, freetype = Counter(), set(), set()
    for member, name, kind in symbols(nm, archive):
        if name.startswith(("Brotli", "kBrotli", "_kBrotli")):
            raise ValueError(f"Unisolated Brotli symbol {name} in {member}")
        if kind == "U":
            if name.startswith(PREFIX):
                required.add(name)
                if "libfreetype2." in member:
                    freetype.add(name)
        elif kind in STRONG:
            if "libbrotli." in member and not name.startswith(PREFIX):
                raise ValueError(f"Unexpected public definition {name} in {member}")
            defined[name] += 1
    if duplicate := {name for name, count in defined.items() if count > 1}:
        raise ValueError(f"Repeated strong definitions: {sorted(duplicate)[:10]}")
    if overlap := public & defined.keys():
        raise ValueError(f"Ambiguous compression providers: {sorted(overlap)[:10]}")
    if missing := required - defined.keys():
        raise ValueError(f"Unresolved private references: {sorted(missing)}")
    if PREFIX + "BrotliDecoderDecompress" not in freetype:
        raise ValueError("Missing private FreeType WOFF2 decoder reference")
    print(f"Verified {len(members)} unique objects with {len(dependencies)} compression archives")


if __name__ == "__main__":
    target, library, directory, ar, nm = sys.argv[1:]
    # Android predates the first registry release for this ABI. Accept the
    # local .a files when available, and always check the private symbols.
    if target == "aarch64-linux-android":
        deps = list(Path(directory).glob("*.a"))
    else:
        deps = compression(target, Path(directory))
    check(Path(library), deps, ar, nm)
