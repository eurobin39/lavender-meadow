#!/usr/bin/env python3
"""Archive a buildable checkout and the complete ancestry of one revision."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-C", str(repo), *args], text=True, encoding="utf-8"
    ).strip()


def package(repo, revision, output):
    commit = git(repo, "rev-parse", "--verify", revision + "^{commit}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp)
        tree = stage / "Lavender_Meadow_Source"
        tree.mkdir()
        template = stage / "empty-template"
        template.mkdir()
        git(tree, "init", "-q", "--template=" + str(template), "-b", "submission")
        git(tree, "config", "core.logAllRefUpdates", "false")
        git(tree, "-c", "gc.auto=0", "fetch", "-q", "--no-tags", "--no-recurse-submodules",
            "--no-write-fetch-head", str(repo), commit)
        git(tree, "update-ref", "refs/heads/submission", commit)

        # Previews already occupy full blobs in the real history. Keep one
        # copy of each in the ZIP while materialising every source and 3D asset.
        git(tree, "config", "core.sparseCheckout", "true")
        (tree / ".git/info").mkdir(exist_ok=True)
        (tree / ".git/info/sparse-checkout").write_text(
            "/*\n!*.mp4\n!/renders/\n!/notes/first-review/\n"
            "!/atelier/*.png\n!/friend-character/*.png\n"
            "!/friend-character/player/Gameplay.png\n!/friend-character/player/Meadow.png\n",
            encoding="utf-8",
        )
        git(tree, "read-tree", "-mu", "HEAD")
        git(tree, "repack", "-a", "-d", "-q")
        git(tree, "fsck", "--full", "--strict")
        if git(tree, "status", "--porcelain") or git(tree, "remote"):
            raise RuntimeError("The archived checkout must be clean and self-contained.")
        if git(tree, "rev-list", "HEAD") != git(repo, "rev-list", commit):
            raise RuntimeError("The archived ancestry differs from the requested revision.")

        archive = stage / "source.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED,
                             compresslevel=6) as out:
            for path in sorted(tree.rglob("*")):
                if path.is_file():
                    method = zipfile.ZIP_STORED if path.suffix == ".pack" else zipfile.ZIP_DEFLATED
                    out.write(path, path.relative_to(stage), compress_type=method)
        with zipfile.ZipFile(archive) as check:
            corrupt = check.testzip()
            if corrupt:
                raise RuntimeError("ZIP checksum failure in " + corrupt)
        os.replace(archive, output)
    return commit


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--revision", default="HEAD")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    result = package(root, args.revision, args.output.expanduser().resolve())
    print(f"{result}  {args.output}")
