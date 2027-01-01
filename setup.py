"""Install the pinned FastSpice CLI for GitHub Actions. Standard library only."""
import hashlib
import os
from pathlib import Path
import platform
import re
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
VERSION = "1.3.0"
TARGETS = {
    ("Linux", "arm64"): "aarch64-unknown-linux-musl",
    ("Linux", "x64"): "x86_64-unknown-linux-musl",
    ("Darwin", "arm64"): "aarch64-apple-darwin",
    ("Windows", "arm64"): "aarch64-pc-windows-msvc",
    ("Windows", "x64"): "x86_64-pc-windows-msvc",
}


def install(target, folder):
    windows = "windows" in target
    name = "fastspice-" + VERSION + "-" + target
    archive = name + (".zip" if windows else ".tar.gz")
    binary = "fastspice.exe" if windows else "fastspice"
    checksums = {path: digest for digest, path in
                 (line.split() for line in (ROOT / "SHA256SUMS").read_text().splitlines())}
    expected = checksums["cli/" + archive]
    url = f"https://github.com/xuio/fastspice/releases/download/v{VERSION}/{archive}"
    temp = folder / archive
    with urllib.request.urlopen(url, timeout=90) as response:
        temp.write_bytes(response.read())
    if hashlib.sha256(temp.read_bytes()).hexdigest() != expected:
        raise SystemExit("FastSpice release checksum mismatch")
    programs = [binary]
    if target == "x86_64-unknown-linux-musl":
        programs.append("fastspice-ami")
    # Windows x64 models also run under Wine on x64 Linux and Apple silicon.
    if target.startswith("x86_64-") or target == "aarch64-apple-darwin":
        programs.append("fastspice-ami.exe")
    with (zipfile.ZipFile(temp) if windows else tarfile.open(temp)) as package:
        for filename in [*programs, "LICENSE", "THIRD_PARTY.md"]:
            path = name + "/" + filename
            data = package.read(path) if windows else package.extractfile(path).read()
            (folder / filename).write_bytes(data)
    temp.unlink()
    for program in programs:
        (folder / program).chmod(0o755)
    return folder / binary


def main():
    arch = os.getenv("RUNNER_ARCH", platform.machine()).lower()
    arch = {"aarch64": "arm64", "amd64": "x64", "x86_64": "x64"}.get(arch, arch)
    target = TARGETS.get((platform.system(), arch))
    if not target:
        raise SystemExit("Expected Linux or Windows x64-v3/arm64, or macOS arm64")
    jobs = os.getenv("FS_JOBS", "auto")
    if not re.fullmatch(r"auto|max|[1-9][0-9]*", jobs):
        raise SystemExit("Expected jobs to be auto, max or a positive integer")
    decks = []
    if os.getenv("FS_PATH"):
        source = Path(os.environ["FS_PATH"]).absolute()
        # A directory can contain both a sheet and its exported netlist.
        # Only run .asc files when selected explicitly.
        if source.is_dir():
            decks = sorted(f for f in source.iterdir() if f.is_file() and f.suffix.lower() in (".net", ".cir"))
        elif source.is_file() and source.suffix.lower() in (".net", ".cir", ".asc"):
            decks = [source]
        else:
            raise SystemExit("Expected a .net, .cir or .asc file or a directory of netlists")
        if not decks:
            raise SystemExit("No .net or .cir decks found")
        if len({f.stem.casefold() for f in decks}) != len(decks):
            raise SystemExit("Give each deck a distinct stem to avoid output collisions")
    folder = Path(tempfile.mkdtemp(prefix="fastspice-", dir=os.environ["RUNNER_TEMP"]))
    exe = install(target, folder)
    subprocess.run([exe, "--version"], check=True)
    for name, value in (("GITHUB_PATH", str(folder)), ("GITHUB_OUTPUT", "version=" + VERSION)):
        with open(os.environ[name], "a", encoding="utf-8") as f:
            print(value, file=f)
    if decks:
        raise SystemExit(subprocess.call([exe, "batch", *decks, "--jobs", jobs, "--notices", "summary"]))


if __name__ == "__main__":
    main()
