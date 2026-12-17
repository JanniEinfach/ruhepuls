"""Builds the files of a release: the program as a zip, the installer and their checksums.

    python tools/build.py --repository OWNER/NAME

The result lies in `dist`. The zip is the same byte for byte wherever it is built from the same
files, so anybody can check a release. That is why it is not compressed: every version of Python
compresses a little differently, and half a megabyte is not worth it.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ruhepuls import VERSION  # noqa: E402

DIST = ROOT / "dist"
DOCUMENTS = ("README.md", "README.de.md", "CHANGELOG.md", "LICENSE", "THIRD_PARTY.md")
EPOCH = (1980, 1, 1, 0, 0, 0)  # no build time inside the zip
BOM = b"\xef\xbb\xbf"


def contents() -> dict[str, bytes]:
    """Name in the zip -> content."""
    package = ROOT / "ruhepuls"
    files = [path for path in package.rglob("*") if path.is_file() and "__pycache__" not in path.parts]
    found = {path.relative_to(ROOT).as_posix(): path.read_bytes() for path in files}
    found["start.py"] = (ROOT / "start.py").read_bytes()
    found["uninstall.ps1"] = script("uninstall.ps1")
    found |= {name: (ROOT / name).read_bytes() for name in DOCUMENTS if (ROOT / name).is_file()}
    return found


def script(name: str, values: dict[str, str] | None = None) -> bytes:
    """A PowerShell script with its values filled in. The mark at the start (BOM) tells Windows
    PowerShell 5.1 that the file is UTF-8."""
    text = (ROOT / "installer" / name).read_text(encoding="utf-8-sig")
    for key, value in (values or {}).items():
        text = text.replace(f"@{key}@", value)
    return BOM + text.replace("\r\n", "\n").replace("\n", "\r\n").encode()


def pack(files: dict[str, bytes], target: Path) -> str:
    """Writes the zip and returns its SHA-256."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as archive:
        for name in sorted(files):
            entry = zipfile.ZipInfo(name, EPOCH)
            entry.create_system = 0  # otherwise it depends on where the zip is made
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, files[name])
    return hashlib.sha256(target.read_bytes()).hexdigest()


def build(repository: str, target: Path = DIST) -> dict[str, str]:
    """Builds everything and returns name -> SHA-256."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repository):
        raise SystemExit("--repository must look like OWNER/NAME")
    target.mkdir(parents=True, exist_ok=True)
    for old in target.iterdir():
        old.unlink()
    archive = target / f"ruhepuls-{VERSION}.zip"
    digest = pack(contents(), archive)
    values = {"REPOSITORY": repository, "VERSION": VERSION, "HASH": digest}
    (target / "install.ps1").write_bytes(script("install.ps1", values))
    sums = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(target.iterdir())}
    lines = "".join(f"{digest}  {name}\n" for name, digest in sums.items())
    (target / "SHA256SUMS").write_text(lines, encoding="ascii", newline="\n")
    return sums


if __name__ == "__main__":
    options = argparse.ArgumentParser(description="Builds the files of a release.")
    options.add_argument("--repository", required=True, metavar="OWNER/NAME")
    for name, digest in build(options.parse_args().repository).items():
        print(digest, name)
