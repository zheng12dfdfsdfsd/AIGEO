"""产物包落盘与流式 zip：路径防穿越 + 逐文件 sha256 校验。

约定：
- 所有相对路径先做穿越检查，再解析到产物根目录内；
- zip 逐文件流式写入临时文件，不在内存中拼接大包；
- 写入时边读边算 sha256，与 manifest 不一致立即失败。
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

_CHUNK = 1024 * 1024


class ArtifactPathError(ValueError):
    """产物相对路径越界或非法。"""


class ArtifactIntegrityError(ValueError):
    """产物文件缺失或 sha256 与 manifest 不一致。"""


@dataclass(frozen=True)
class ZipBundle:
    path: Path
    sha256: str
    size: int


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_within(base: Path, relative: str) -> Path:
    """把产物内相对路径解析到 base 下；拒绝绝对路径与 ``..`` 穿越。"""
    value = (relative or "").strip().replace("\\", "/")
    if not value:
        raise ArtifactPathError("产物路径不能为空")
    pure = PurePosixPath(value)
    if pure.is_absolute() or ".." in pure.parts:
        raise ArtifactPathError(f"产物路径越界：{relative}")
    base_resolved = base.resolve()
    target = (base_resolved / value).resolve()
    if not target.is_relative_to(base_resolved):
        raise ArtifactPathError(f"产物路径越界：{relative}")
    return target


def new_temp_zip(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix="artifact-", suffix=".zip", dir=directory)
    os.close(handle)
    return Path(name)


def write_zip(
    target: Path,
    sources: Iterable[tuple[str, bytes | Path, str]],
) -> ZipBundle:
    """把 ``(arcname, bytes|path, expected_sha256)`` 写成 zip，返回整体摘要。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(
        target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True
    ) as archive:
        for arcname, source, expected in sources:
            if isinstance(source, bytes):
                actual = sha256_bytes(source)
                if expected and actual != expected:
                    raise ArtifactIntegrityError(f"产物内容校验失败：{arcname}")
                archive.writestr(arcname, source)
            else:
                _add_verified_file(archive, arcname, source, expected)
    return ZipBundle(path=target, sha256=sha256_file(target), size=target.stat().st_size)


def _add_verified_file(
    archive: zipfile.ZipFile, arcname: str, source: Path, expected: str
) -> None:
    if not source.is_file():
        raise ArtifactIntegrityError(f"产物文件缺失：{arcname}")
    digest = hashlib.sha256()
    with source.open("rb") as reader, archive.open(arcname, "w") as writer:
        while chunk := reader.read(_CHUNK):
            digest.update(chunk)
            writer.write(chunk)
    if expected and digest.hexdigest() != expected:
        raise ArtifactIntegrityError(f"产物文件校验失败：{arcname}")


__all__ = [
    "ArtifactIntegrityError",
    "ArtifactPathError",
    "ZipBundle",
    "ensure_within",
    "new_temp_zip",
    "sha256_bytes",
    "sha256_file",
    "write_zip",
]
