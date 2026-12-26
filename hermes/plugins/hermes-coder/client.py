"""Install the reviewed Coder release without root or a system package manager."""
import hashlib
import os
import platform
import shutil
import tarfile
import tempfile

import requests

VERSION = "2.40.4"
ARCHIVE = f"coder_{VERSION}_linux_amd64.tar.gz"
SOURCE = f"https://github.com/coder/coder/releases/download/v{VERSION}/{ARCHIVE}"
ARCHIVE_SHA256 = "37dca976518546702595ae758dbdb9620fcb95ab62ee7951bc0efda009dd3d8a"
CLI_SHA256 = "b9c147c4728d907c9474af2aa15124e729ad8bf32f087a2d580cef72d43724fc"


def verify(stream, expected):
    stream.seek(0)
    if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
        raise RuntimeError("Coder checksum mismatch")
    stream.seek(0)


def install(directory):
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        raise RuntimeError("This release requires Linux amd64")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = directory / f"coder-{VERSION}"
    if target.is_file() and not target.is_symlink():
        with target.open("rb") as cached:
            verify(cached, CLI_SHA256)
        return target
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        with tempfile.TemporaryFile(dir=tmp) as archive:
            with requests.get(SOURCE, stream=True, timeout=(10, 90)) as response:
                response.raise_for_status()
                for chunk in response.iter_content(1024 * 1024):
                    archive.write(chunk)
                    if archive.tell() > 256 * 1024 * 1024:
                        raise RuntimeError("Oversized Coder archive")
            verify(archive, ARCHIVE_SHA256)
            with tarfile.open(fileobj=archive, mode="r|gz") as tar:
                for member in tar:
                    if member.name in ("coder", "./coder") and member.isfile():
                        break
                else:
                    raise RuntimeError("Missing Coder binary")
                with tempfile.NamedTemporaryFile(mode="w+b", dir=tmp, delete=False) as binary:
                    shutil.copyfileobj(tar.extractfile(member), binary)
                    binary.flush()
                    verify(binary, CLI_SHA256)
                    os.fchmod(binary.fileno(), 0o500)
        os.replace(binary.name, target)
    return target
