"""Fetch PDFium's pinned GN inputs without depot_tools or a mutable checkout."""

import base64
import hashlib
import json
import os
import re
import subprocess
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

VENDOR = Path(__file__).resolve().parents[1] / "vendor/pdfium"
LOCK = VENDOR / "sources.json"


def safe_name(name):
    path = PurePosixPath(name)
    if (
        not path.parts
        or path.is_absolute()
        or ".." in path.parts
        or path.as_posix() != name
        or any(c in name for c in "\r\n\\:")
    ):
        raise ValueError(f"Invalid source path: {name!r}")
    return name


def lock():
    sources = json.loads(LOCK.read_text(encoding="utf-8"))
    for name, source in sources.items():
        if (
            not re.fullmatch(r"[a-z0-9_-]+", name)
            or not re.fullmatch(
                r"https://(pdfium|chromium)\.googlesource\.com/[a-zA-Z0-9_.\-/]+",
                source["repository"],
            )
            or not re.fullmatch("[0-9a-f]{40}", source["revision"])
            or not re.fullmatch("[0-9a-f]{64}", source["sha256"])
        ):
            raise ValueError(f"Invalid source lock: {name}")
        if source.get("path"):
            safe_name(source["path"])
        if source["dest"]:
            safe_name(source["dest"])
    return sources


def archive_files(path):
    files = {}
    with tarfile.open(path, "r:gz") as archive:
        for entry in archive:
            name = safe_name(entry.name)
            if entry.isdir():
                continue
            if not entry.isfile() or name in files:
                raise ValueError(f"Unsupported or duplicate Gitiles member: {name}")
            files[name] = archive.extractfile(entry).read()
    if not files:
        raise ValueError(f"Empty Gitiles archive: {path}")
    return files


def tree_digest(files):
    # Gitiles stamps the request time on tar entries. Bind every relative path
    # and byte without relying on timestamps, archive order or gzip metadata.
    digest = hashlib.sha256()
    for name, data in sorted(files.items()):
        digest.update(name.encode("utf-8") + b"\0")
        digest.update(hashlib.sha256(data).digest())
    return digest.hexdigest()


def read_source(path, source):
    if source.get("text"):
        data = base64.b64decode(path.read_bytes(), validate=True)
        files = {source["dest"]: data}
        digest = hashlib.sha256(data).hexdigest()
    else:
        raw = archive_files(path)
        digest = tree_digest(raw)
        files = {
            (PurePosixPath(source["dest"]) / name).as_posix(): data for name, data in raw.items()
        }
    if digest != source["sha256"]:
        raise ValueError(f"SHA-256 mismatch for {path.name}: {digest}")
    return files


def obtain(name, source, cache, offline):
    revision = source["revision"]
    suffix = ".b64" if source.get("text") else ".tar.gz"
    path = cache / f"{name}-{revision}{suffix}"
    if path.is_file():
        return read_source(path, source)
    if offline:
        raise FileNotFoundError(path)
    repository = source["repository"]
    if source.get("text"):
        url = f"{repository}/+/{revision}/{source['path']}?format=TEXT"
    else:
        directory = "/" + source["path"] if source.get("path") else ""
        url = f"{repository}/+archive/{revision}{directory}.tar.gz"
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as temp:
        staged = Path(temp) / path.name
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "--retry",
                "4",
                "--retry-all-errors",
                "--max-time",
                "600",
                "-o",
                staged,
                url,
            ],
            check=True,
        )
        files = read_source(staged, source)
        os.replace(staged, path)
    return files


def prepare(cache, work, offline):
    sources = lock()
    root = work / ("src-" + hashlib.sha256(LOCK.read_bytes()).hexdigest()[:16])
    seen = set()
    with ThreadPoolExecutor(max_workers=4) as pool:
        downloads = [
            pool.submit(obtain, name, source, cache, offline) for name, source in sources.items()
        ]
        for download in downloads:
            for name, data in download.result().items():
                if name.casefold() in seen:
                    raise ValueError(f"Overlapping locked sources: {name}")
                seen.add(name.casefold())
                path = root / name
                if path.is_file() and path.read_bytes() == data:
                    continue
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(data)
    return root
