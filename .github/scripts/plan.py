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


def recipe_digest(revision="HEAD"):
    tree = subprocess.check_output(
        [
            "git",
            "ls-tree",
            "-r",
            revision,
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


def verified_base_run():
    """Find a successful dispatch on this PR's exact base, never PR-produced archives."""
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    sha = event["pull_request"]["base"]["sha"]
    path = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/workflows/release.yml/runs"
    runs = json.loads(
        gh("api", f"{path}?event=workflow_dispatch&branch=main&head_sha={sha}&status=success")
    )
    return next((str(run["id"]) for run in runs["workflow_runs"] if run["head_sha"] == sha), None)


def restore(run_id, rows, *, complete=False):
    pr_check = complete and os.environ["GITHUB_EVENT_NAME"] == "pull_request"
    if not run_id.isdecimal() or (os.environ["GITHUB_REF"] != "refs/heads/main" and not pr_check):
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
    if complete and recipe_digest(sha) != WOFF2_RECIPE:
        raise ValueError("The previous run did not build the reviewed WOFF2 recipe")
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
    if complete:
        if run["conclusion"] != "success" or "verify" not in passed or "checksums" not in available:
            if pr_check:
                return  # No verified baseline. Rebuild the three targets for this PR.
            raise ValueError("A successful main verify job and its checksums are required")
        gh("run", "download", run_id, "--name", "checksums", "--dir", "previous")
        checksums = Path("previous/SHA256SUMS").read_text().splitlines()
        expected = {name: digest for digest, name in map(str.split, checksums)}
        names = {archive_name(r["component"], r["target"]) for r in matrix()}
        if len(checksums) != len(names) or expected.keys() != names:
            raise ValueError("Incomplete baseline SDK matrix")
    for row in rows:
        job = "build ({component}, {target}, {runner}, {os})".format(**row)
        if row["os"] in ("darwin", "ios"):
            job = "Apple SDKs (macos-26 arm64)"
        name = archive_name(row["component"], row["target"])
        archive = Path("reuse") / name
        if not archive.is_file():
            if job not in passed or name.removesuffix(".tar.xz") not in available:
                if complete and not pr_check:
                    raise ValueError(f"Missing successful build artifact: {name}")
                continue
            print(f"Reusing {name} from {sha}", file=sys.stderr)
            gh("run", "download", run_id, "--name", name.removesuffix(".tar.xz"), "--dir", "reuse")
        if not archive.is_file():
            raise ValueError(f"Missing archive {name}")
        if complete:
            with archive.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected[name]:
                    raise ValueError(f"Checksum mismatch for restored {name}")


if __name__ == "__main__":
    rows = matrix(apple=os.environ["APPLE"] == "true")
    if os.environ.get("WOFF2_PATCH") == "true":
        if recipe_digest() != WOFF2_RECIPE:
            raise ValueError("The WOFF2-only patch requires the reviewed native recipe")
        restore_unchanged(rows)
        if previous := os.environ.get("REUSE_RUN"):
            restore(previous, rows, complete=True)
    elif previous := os.environ.get("REUSE_RUN"):
        restore(previous, rows)
    elif os.environ["GITHUB_EVENT_NAME"] == "pull_request" and recipe_digest() == WOFF2_RECIPE:
        restore_unchanged(rows)
        if previous := verified_base_run():
            restore(previous, rows, complete=True)
    todo = [
        r for r in rows if not (Path("reuse") / archive_name(r["component"], r["target"])).exists()
    ]
    print("restored=" + str(len(rows) - len(todo)))
    apple = [r["target"] for r in todo if r["os"] in ("darwin", "ios")]
    others = [r for r in todo if r["target"] not in apple]
    print("apple=" + json.dumps(apple))
    print("matrix=" + json.dumps({"include": others}))
    print("build=" + ("true" if others else "false"))
