"""Verify pinned UI source archives, downloading only the inputs for this target."""

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "https://github.com/scoop-lang/scoop-ui-support/releases/download"
SOURCE_TAG = "sources-skia-f326a1e25fc7"


def checksums():
    lines = (ROOT / "vendor/skia/SHA256SUMS").read_text(encoding="ascii").splitlines()
    return {name: digest for digest, name in (line.split() for line in lines)}


def verify(path, expected):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"SHA-256 mismatch for {path}")


def obtain(name, directory):
    project, revision = name.rsplit("-", 1)
    upstream = {"libwebp": "webmproject/libwebp", "brotli": "google/brotli"}
    if project in upstream:
        filename = name + ".tar.gz"
        url = f"https://codeload.github.com/{upstream[project]}/tar.gz/{revision}"
    else:
        filename = name + ".tar.xz"
        url = f"{URL}/{SOURCE_TAG}/{filename}"
    digest = checksums()[filename]
    path = directory / filename
    if path.is_file():
        verify(path, digest)
        return path
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as temp:
        staged = Path(temp) / filename
        subprocess.run(
            ["curl", "-fsSL", "--retry", "4", "-o", staged, url],
            check=True,
        )
        verify(staged, digest)
        os.replace(staged, path)
    return path
