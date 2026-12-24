"""Keeps every version of a test data pool as a file of its own.

The files are in the folder ``.history`` next to the pools. They hold complete
pools, so any of them can be read and restored without the others.
"""

import json
import os
import shutil
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Optional

from .values import to_json

if os.name == "nt":
    import msvcrt

    def _try_lock(file) -> None:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)

    def _unlock(file) -> None:
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(file) -> None:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(file) -> None:
        fcntl.flock(file, fcntl.LOCK_UN)


LOCK_SECONDS = 30.0


def _patiently(action: Callable[[], Any], seconds: float = 2.0) -> Any:
    """Windows refuses to replace a file while somebody reads it. That passes quickly."""
    end = time.monotonic() + seconds
    while True:
        try:
            return action()
        except PermissionError:
            if os.name != "nt" or time.monotonic() > end:
                raise
            time.sleep(0.01)


def read_json(path: Path) -> Optional[dict[str, Any]]:
    """The content of a file, or None if there is none."""
    try:
        text = _patiently(lambda: path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    return json.loads(text)


def write_json(path: Path, data: dict[str, Any]):
    """Write in one step, so that a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(to_json(data, indent=2), encoding="utf-8")
    _patiently(lambda: os.replace(temporary, path))


class PoolHistory:
    """The versions of one pool. ``name`` must be safe as a file name."""

    def __init__(self, pools_dir: Path, name: str):
        self._folder = pools_dir / ".history" / name
        self._lock_file = pools_dir / ".history" / f"{name}.lock"

    @contextmanager
    def lock(self):
        """Keep other threads and programs from changing the pool in the meantime.

        The system gives the lock back when a program ends, however it ends.
        """
        self._lock_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self._lock_file, "a+b") as file:
            end = time.monotonic() + LOCK_SECONDS
            while True:
                try:
                    file.seek(0)
                    _try_lock(file)
                    break
                except (BlockingIOError, PermissionError):
                    if time.monotonic() > end:
                        raise TimeoutError(
                            "The pool is being changed by another program. Try again later."
                        ) from None
                    time.sleep(0.02)
            try:
                yield
            finally:
                _unlock(file)

    def numbers(self) -> list[int]:
        """The kept versions, oldest first."""
        names = (path.stem for path in self._folder.glob("*.json"))
        return sorted(int(name) for name in names if name.isdecimal())

    def _path(self, number: int) -> Path:
        return self._folder / f"{number:06d}.json"

    def read(self, number: int) -> Optional[dict[str, Any]]:
        return read_json(self._path(number))

    def write(self, number: int, entry: dict[str, Any]):
        write_json(self._path(number), entry)

    def forget(self):
        """Delete all versions for good."""
        shutil.rmtree(self._folder, ignore_errors=True)
