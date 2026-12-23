"""Allow maintainers to carry matching SDKs forward when hosted runners go offline."""

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from release import archive_name, matrix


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
    if previous := os.environ.get("REUSE_RUN"):
        restore(previous, rows)
    todo = [
        r for r in rows if not (Path("reuse") / archive_name(r["component"], r["target"])).exists()
    ]
    print("restored=" + str(len(rows) - len(todo)))
    apple = [r["target"] for r in todo if r["os"] in ("darwin", "ios")]
    others = [r for r in todo if r["target"] not in apple]
    print("apple=" + json.dumps(apple))
    print("matrix=" + json.dumps({"include": others}))
    print("build=" + ("true" if others else "false"))
