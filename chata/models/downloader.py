"""Model download, integrity checking and management in the per-user cache.

A model counts as ready only when its manifest exists and every file has the expected size.
The manifest is written after a verified download. Hashes are compared on demand (`verify=True`):
SHA-256 for LFS files, the git blob id for small ones, both as reported by the Hugging Face API.
"""
import hashlib
import json
import os
import shutil
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from huggingface_hub import HfApi, snapshot_download
from tqdm.auto import tqdm

from chata.core import launch
from chata.models import layout
from chata.core.paths import models_dir

ProgressFn = Callable[[int, int], None]  # (bytes done, bytes total)
StageFn = Callable[[str], None]  # "verifying" | "downloading"
MANIFEST = ".chata-manifest.json"


class Cancelled(Exception):
    """The download was stopped on request; partial files are kept for resuming."""


class Status(Enum):
    READY = "ready"
    INCOMPLETE = "incomplete"  # no manifest, missing files or wrong sizes


@dataclass(frozen=True)
class RemoteFile:
    path: str
    size: int
    sha256: str | None  # LFS files
    blob_id: str  # git object id, used for files that are not in LFS


@dataclass(frozen=True)
class InstalledModel:
    repo_id: str
    path: Path
    status: Status
    size_bytes: int


def local_dir(repo_id: str) -> Path:
    return models_dir() / repo_id.replace("/", "--")


def _repo_id(path: Path) -> str:
    return path.name.replace("--", "/", 1)


def _read_manifest(path: Path) -> list[RemoteFile] | None:
    try:
        raw = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
        return [RemoteFile(**f) for f in raw["files"]]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_manifest(path: Path, repo_id: str, revision: str, files: list[RemoteFile]) -> None:
    data = {"repo_id": repo_id, "revision": revision,
            "files": [f.__dict__ for f in files]}
    (path / MANIFEST).write_text(json.dumps(data, indent=1), encoding="utf-8")


def status(path: Path) -> Status:
    """Fast check (no hashing, works offline): manifest present and all sizes match."""
    files = _read_manifest(path)
    if not files:
        return Status.INCOMPLETE
    for f in files:
        p = path / f.path
        if not p.is_file() or p.stat().st_size != f.size:
            return Status.INCOMPLETE
    return Status.READY


def is_ready(path: Path) -> bool:
    return status(path) == Status.READY and layout.has_weights(path)


def _dir_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def installed() -> list[InstalledModel]:
    return [
        InstalledModel(_repo_id(p), p, status(p), _dir_size(p))
        for p in sorted(models_dir().iterdir())
        if p.is_dir()
    ]


def delete(repo_id: str) -> None:
    shutil.rmtree(local_dir(repo_id), ignore_errors=True)


def _digest(path: Path, rf: RemoteFile, on_bytes: Callable[[int], None]) -> str:
    if rf.sha256:
        h = hashlib.sha256()
    else:  # git blob id: sha1 over "blob <size>\0" + content
        h = hashlib.sha1(f"blob {rf.size}\0".encode())
    with path.open("rb") as f:
        while chunk := f.read(8 * 1024 * 1024):
            h.update(chunk)
            on_bytes(len(chunk))
    return h.hexdigest()


def _file_ok(path: Path, rf: RemoteFile, deep: bool, on_bytes: Callable[[int], None]) -> bool:
    if not path.is_file() or path.stat().st_size != rf.size:
        return False
    if not deep:
        return True
    return _digest(path, rf, on_bytes) == (rf.sha256 or rf.blob_id)


def _discard(root: Path, rel: str) -> None:
    """Remove a file and the download metadata that would make huggingface_hub trust it."""
    (root / rel).unlink(missing_ok=True)
    meta = root / ".cache" / "huggingface" / "download"
    for suffix in (".metadata", ".incomplete", ".lock"):
        (meta / f"{rel}{suffix}").unlink(missing_ok=True)


def download(repo_id: str, progress: ProgressFn, stage: StageFn = lambda _s: None,
             verify: bool = False, token: str | None = None) -> Path:
    """Download or repair a model. Safe to run on a partial or damaged copy.

    Existing files with a wrong size (or, with verify=True, a wrong hash) are removed and
    fetched again; intact files are kept. Runs inside the `chata.models.fetch` subprocess (see `fetch`).
    """
    token = token or None  # empty string means anonymous
    info = HfApi(token=token).model_info(repo_id, files_metadata=True)
    files = [
        RemoteFile(s.rfilename, s.size or 0, s.lfs.sha256 if s.lfs else None, s.blob_id or "")
        for s in info.siblings or []
    ]
    path = local_dir(repo_id)

    if path.exists():
        stage("verifying")
        present = [f for f in files if (path / f.path).exists()]
        total = sum(f.size for f in present) if verify else 0
        done = 0

        def on_bytes(n: int) -> None:
            nonlocal done
            done += n
            progress(done, total)

        for f in present:
            if not _file_ok(path / f.path, f, verify, on_bytes):
                _discard(path, f.path)

    stage("downloading")
    bars: dict[int, tqdm] = {}

    class Aggregate(tqdm):
        """Reports progress of the largest byte bar.

        huggingface_hub draws an overall bar next to per-file bars; summing them would double count.
        """

        def __init__(self, *args, **kwargs):
            kwargs.pop("name", None)
            kwargs["file"] = open(os.devnull, "w")  # the UI shows progress, keep the console quiet
            super().__init__(*args, **kwargs)
            if self.unit == "B":
                bars[id(self)] = self

        def update(self, n=1):
            result = super().update(n)
            if self.unit == "B":
                main = max(bars.values(), key=lambda b: b.total or 0)
                if main.total:
                    progress(int(main.n), int(main.total))
            return result

    snapshot_download(repo_id, revision=info.sha, local_dir=path, tqdm_class=Aggregate, token=token)

    bad = [f.path for f in files if not _file_ok(path / f.path, f, False, lambda _n: None)]
    if bad:
        raise RuntimeError(f"Incomplete download, bad files: {', '.join(bad)}")
    if not layout.has_weights(path):
        raise RuntimeError(f"{repo_id} is not in OpenVINO format ({layout.TEXT_WEIGHTS} missing)")
    _write_manifest(path, repo_id, info.sha or "", files)
    return path


def fetch(repo_id: str, progress: ProgressFn, stage: StageFn = lambda _s: None, verify: bool = False,
          token: str | None = None, cancel: threading.Event | None = None) -> Path:
    """Run `download` in a child process so it can be stopped at any moment.

    Hugging Face's multi-threaded (xet) downloader cannot be interrupted from inside Python, but killing
    the process is instant, and the partial files it leaves behind are picked up by the next run.
    """
    env = dict(os.environ)
    if token:
        env["HF_TOKEN"] = token  # not in argv: command lines are visible to other users
    program, args = launch.command("chata.models.fetch", [repo_id] + (["--verify"] if verify else []))
    cmd = [program, *args]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)

    errors: list[str] = []
    threading.Thread(target=lambda: errors.extend(proc.stderr), daemon=True).start()
    finished = threading.Event()

    def watch() -> None:
        while not finished.is_set():
            if cancel is not None and cancel.wait(0.2) and proc.poll() is None:
                proc.terminate()
                return

    threading.Thread(target=watch, daemon=True).start()

    failure = ""
    try:
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg["event"] == "progress":
                progress(msg["done"], msg["total"])
            elif msg["event"] == "stage":
                stage(msg["name"])
            elif msg["event"] == "error":
                failure = msg["message"]
        code = proc.wait()
    finally:
        finished.set()
        if proc.poll() is None:
            proc.kill()
    if cancel is not None and cancel.is_set():
        raise Cancelled()
    if code != 0 or failure:
        raise RuntimeError(failure or "".join(errors[-5:]).strip() or f"download exited with code {code}")
    return local_dir(repo_id)
