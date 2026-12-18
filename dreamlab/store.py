"""Write-once local folders with SHA-256 receipts. Not a permissions boundary."""
import hashlib
import json
import platform
import stat
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .config import regular


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read(path):
    return json.loads(regular(path).read_text("utf-8-sig"))


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def sha(path):
    with regular(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def environment():
    from importlib.metadata import version
    from . import __version__
    from gsbench import splats
    return dict(dreamlab=__version__, python=platform.python_version(),
                system=platform.system(), machine=platform.machine(),
                renderer=sha(Path(splats.__file__)),
                packages={k: version(k) for k in ("numpy", "Pillow", "numba")})


def folder(path):
    if not stat.S_ISDIR(path.lstat().st_mode) or path.resolve() != path:
        raise ValueError(f"需要独立目录，拒绝链接：{path}")
    return path


def inventory(root):
    folder(root)
    files = {}
    for f in sorted(root.rglob("*")):
        if f.is_dir():
            folder(f)
        elif f != root / "seal.json":
            files[f.relative_to(root).as_posix()] = sha(f)
    return files


def verify(root):
    saved = read(root / "seal.json")
    if inventory(root) != saved["files"]:
        raise ValueError(f"封存目录有文件变动：{root.name}。请从原始副本恢复")
    return saved


@contextmanager
def staging(dest):
    """Build on the same volume. A failed operation leaves no partial stage."""
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(f"已存在，拒绝覆盖：{dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    folder(dest.parent)
    with tempfile.TemporaryDirectory(prefix=".building-", dir=dest.parent) as td:
        work = Path(td) / "payload"
        work.mkdir()
        yield work
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        work.rename(dest)


def seal(directory, **metadata):
    write(directory / "seal.json", dict(at=now(), files=inventory(directory), **metadata))
