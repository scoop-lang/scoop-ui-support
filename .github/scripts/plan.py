"""Select native builds and verify any reused release or workflow artifacts."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from release import archive_name, matrix

# The v0.1.1 recipe changed only bundled WOFF2 targets. Tie the reuse
# decision to the reviewed native inputs, not to an OS allowlist forever.
WOFF2_RECIPE = "3d160ccb4425943b1360301c87c891e9230a310dc9e890047ddf372d2df0ed22"


def recipe_digest():
    tree = subprocess.check_output(
        [
            "git",
            "ls-tree",
            "-r",
            "HEAD",
            "--",
            "vendor/skia",
            "vendor/pdfium/skia-v0.1.0.sha256",
            "scripts/build_skia.py",
            "scripts/build_skia_windows.py",
            "scripts/build_skia_hmos.py",
            "scripts/release.py",
            "scripts/source.py",
            "scripts/skia_support.py",
            ".github/scripts/build.py",
            ".github/actions/apple-sdk",
            "LICENSE-APACHE",
            "LICENSE-MIT",
        ]
    )
    tools = f"{os.environ['SCOOP_VERSION']} {os.environ['TOOLS_REF']}"
    return hashlib.sha256(tree + tools.encode("ascii")).hexdigest()


def restore_unchanged(rows):
    # Use the same official checksums as the PDFium joint-link gate.
    lock = Path("vendor/pdfium/skia-v0.1.0.sha256")
    hashes = {name: digest for digest, name in map(str.split, lock.read_text().splitlines())}
    for row in rows:
        if row["os"] in ("wasm", "hmos"):
            continue
        name = archive_name(row["component"], row["target"])
        dest = Path("reuse") / name
        dest.parent.mkdir(exist_ok=True)
        url = f"https://github.com/scoop-lang/scoop-ui-support/releases/download/v0.1.0/{name}"
        subprocess.run(["curl", "-fsSL", "--retry", "4", "-o", dest, url], check=True)
        with dest.open("rb") as archive:
            if hashlib.file_digest(archive, "sha256").hexdigest() != hashes[name]:
                raise ValueError(f"Unverified Skia baseline: {name}")
        print(f"Reusing {name} unchanged from v0.1.0", file=sys.stderr)


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


def restore(run_id, rows):
    if not run_id.isdecimal() or os.environ["GITHUB_REF"] != "refs/heads/main":
        raise ValueError("Only a main dispatch can reuse an earlier build")
    path = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{run_id}"
    run = json.loads(gh("api", path))
    if not (
        run["path"] == ".github/workflows/release.yml"
        and run["event"] == "workflow_dispatch"
        and run["head_branch"] == "main"
        and run["head_repository"]["full_name"] == os.environ["GITHUB_REPOSITORY"]
        and run["status"] == "completed"
    ):
        raise ValueError("Expected a completed main build in this repository")
    sha = run["head_sha"]
    subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"], check=True)
    subprocess.run(
        [
            "git",
            "diff",
            "--exit-code",
            "--quiet",
            sha,
            "HEAD",
            "--",
            "scripts/build_skia*.py",
            "scripts/source.py",
            "scripts/skia_support.py",
            ".github/scripts/build.py",
            "vendor/skia",
            "LICENSE-*",
            ":(exclude)vendor/skia/README.md",
        ],
        check=True,
    )
    original = subprocess.check_output(["git", "show", f"{sha}:{run['path']}"], text=True)
    for key in ("SCOOP_VERSION", "TOOLS_REF"):
        if f"  {key}: {os.environ[key]}" not in original.splitlines():
            raise ValueError(f"Toolchain setting changed: {key}")
    jobs = json.loads(gh("api", path + "/jobs?per_page=100"))["jobs"]
    passed = {job["name"] for job in jobs if job["conclusion"] == "success"}
    artifacts = json.loads(gh("api", path + "/artifacts?per_page=100"))["artifacts"]
    available = {a["name"] for a in artifacts if not a["expired"]}
    for row in rows:
        job = "build ({component}, {target}, {runner}, {os})".format(**row)
        if row["os"] in ("darwin", "ios"):
            job = "Apple SDKs (macos-26 arm64)"
        name = archive_name(row["component"], row["target"])
        if job not in passed or name.removesuffix(".tar.xz") not in available:
            continue
        print(f"Reusing {name} from {sha}", file=sys.stderr)
        gh("run", "download", run_id, "--name", name.removesuffix(".tar.xz"), "--dir", "reuse")
        if not (Path("reuse") / name).is_file():
            raise ValueError(f"Missing archive {name}")


if __name__ == "__main__":
    rows = matrix(apple=os.environ["APPLE"] == "true")
    if os.environ.get("WOFF2_PATCH") == "true":
        if os.environ.get("REUSE_RUN") or recipe_digest() != WOFF2_RECIPE:
            raise ValueError("The WOFF2-only patch requires the reviewed native recipe")
        restore_unchanged(rows)
    elif previous := os.environ.get("REUSE_RUN"):
        restore(previous, rows)
    elif os.environ["GITHUB_EVENT_NAME"] == "pull_request" and recipe_digest() == WOFF2_RECIPE:
        restore_unchanged(rows)
    todo = [
        r for r in rows if not (Path("reuse") / archive_name(r["component"], r["target"])).exists()
    ]
    print("restored=" + str(len(rows) - len(todo)))
    apple = [r["target"] for r in todo if r["os"] in ("darwin", "ios")]
    others = [r for r in todo if r["target"] not in apple]
    print("apple=" + json.dumps(apple))
    print("matrix=" + json.dumps({"include": others}))
    print("build=" + ("true" if others else "false"))
