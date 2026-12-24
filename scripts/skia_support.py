"""Target settings and Ninja input tracking for the Skia build."""

import errno
import json
import os
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Target:
    os: str
    arch: str
    variant: str = ""

    @property
    def gn_cpu(self):
        return {"aarch64": "arm64", "x86_64": "x64", "wasm32": "wasm"}[self.arch]

    @property
    def cpu_flag(self):
        return {"aarch64": "-mcpu=generic", "x86_64": "-march=x86-64"}[self.arch]


# Only graphics targets have a Skia recipe. Keep the two MinGW CRTs separate.
TARGETS = {
    "aarch64-apple-darwin": Target("darwin", "aarch64"),
    "x86_64-apple-darwin": Target("darwin", "x86_64"),
    "aarch64-apple-ios": Target("ios", "aarch64"),
    "aarch64-apple-ios-sim": Target("ios", "aarch64", "simulator"),
    "aarch64-unknown-linux-gnu": Target("linux", "aarch64"),
    "x86_64-unknown-linux-gnu": Target("linux", "x86_64"),
    "aarch64-unknown-linux-ohos": Target("hmos", "aarch64"),
    "aarch64-linux-android": Target("android", "aarch64"),
    "x86_64-pc-windows-msvc-ucrt": Target("windows", "x86_64", "msvc-ucrt"),
    "x86_64-w64-windows-llvm-mingw-ucrt": Target("windows", "x86_64", "mingw-ucrt"),
    "x86_64-w64-windows-llvm-mingw-msvcrt": Target("windows", "x86_64", "mingw-msvcrt"),
    "wasm32-unknown-wasmgc": Target("wasm", "wasm32"),
}


def patch_environment(source):
    # Do not let git apply interpret archive paths relative to a parent checkout.
    return dict(os.environ, GIT_CEILING_DIRECTORIES=str(source.resolve().parent))


@contextmanager
def build_lock(path):
    with path.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            while True:
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError as error:
                    # LK_LOCK retries for ten seconds; a real build can take longer.
                    if error.errno not in (errno.EACCES, errno.EDEADLK):
                        raise
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
            yield


def metadata(path):
    path = Path(path)
    info = path.stat()
    return [str(path), info.st_mtime_ns, info.st_size]


def reusable(record, inputs, outputs):
    if not record.exists():
        return False
    saved = json.loads(record.read_text())
    return (
        saved["inputs"] == inputs
        and all(path.exists() for path in outputs)
        and all(
            Path(item[0]).is_file() and metadata(item[0]) == item for item in saved["dependencies"]
        )
    )


def save_record(path, inputs, objects, tools):
    # Ninja consumes compiler depfiles. Collect external headers only after a build.
    dependencies = {Path(tool) for tool in tools}
    command = ["ninja", "-C", str(objects), "-t", "deps"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True, encoding="utf-8") as process:
        names = {line[4:].rstrip("\r\n") for line in process.stdout if line.startswith("    ")}
        if process.wait():
            raise subprocess.CalledProcessError(process.returncode, command)
    for name in names:
        value = (objects / name).resolve()
        if not value.is_relative_to(objects.parent):
            dependencies.add(value)
    state = {"inputs": inputs, "dependencies": [metadata(entry) for entry in sorted(dependencies)]}
    temporary = path.with_suffix(".new")
    temporary.write_text(json.dumps(state, separators=(",", ":")) + "\n")
    temporary.replace(path)
