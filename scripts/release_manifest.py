"""Verify packaged sources against Git and print a local release record."""

import argparse
import ast
import hashlib
import io
import json
import subprocess
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def describe(ref: str, wheel: Path) -> dict[str, str | int]:
    commit = (
        git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
        .decode()
        .strip()
    )
    tree = git(
        "-c",
        "core.autocrlf=false",
        "-c",
        "core.eol=lf",
        "archive",
        "--format=zip",
        commit,
        "src/cinema_agg",
        "uv.lock",
        "requirements.txt",
    )
    data = wheel.read_bytes()
    with ZipFile(io.BytesIO(tree)) as source, ZipFile(io.BytesIO(data)) as package:
        expected = {
            entry.filename.removeprefix("src/")
            for entry in source.infolist()
            if entry.filename.startswith("src/cinema_agg/") and not entry.is_dir()
        }
        # Wheel metadata has its own RECORD and is covered by the whole-wheel digest.
        files = [
            entry.filename
            for entry in package.infolist()
            if not entry.is_dir()
            and not entry.filename.split("/")[0].endswith(".dist-info")
        ]
        if sorted(files) != sorted(expected):
            raise ValueError(f"{wheel.name}: missing, duplicate or extra package files")
        for name in sorted(expected):
            actual = package.read(name)
            if name.endswith(".py"):
                actual = actual.replace(b"\r\n", b"\n")
            if actual != source.read("src/" + name):
                raise ValueError(f"{name} differs from {commit}")

        module = ast.parse(package.read("cinema_agg/server/database.py"))
        (revision,) = [
            ast.literal_eval(node.value)
            for node in module.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(t, ast.Name) and t.id == "SCHEMA_REVISION"
                for t in node.targets
            )
        ]
        if f"cinema_agg/server/migrations/versions/{revision}.py" not in expected:
            raise ValueError(f"Missing schema migration {revision}")
        return {
            "commit": commit,
            "schema": revision,
            "package_files": len(files),
            "wheel": wheel.name,
            "wheel_sha256": sha256(data),
            "uv_lock_sha256": sha256(source.read("uv.lock")),
            "requirements_sha256": sha256(source.read("requirements.txt")),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--rollback-ref", required=True)
    parser.add_argument("--rollback-wheel", type=Path, required=True)
    args = parser.parse_args()
    record = {
        "candidate": describe(args.ref, args.wheel),
        "rollback": describe(args.rollback_ref, args.rollback_wheel),
    }
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
