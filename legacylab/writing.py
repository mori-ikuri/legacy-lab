"""Writing files: new databases, and changes that happen completely or not at all."""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Callable, List, Tuple


class Refused(Exception):
    """A command stopped without writing anything."""


def create_database(output: Path, fill: Callable[[sqlite3.Connection], None]) -> None:
    """Create a new SQLite file at output and fill it.

    Stops if output already exists. Missing parent folders are created. If
    filling fails, the new file is removed.
    """
    output = Path(output)
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with open(output, "xb"):
            pass
    except FileExistsError:
        raise Refused(f"output already exists, not overwriting: {output}") from None
    except OSError as error:
        raise Refused(f"cannot create {output}: {error}") from None
    try:
        conn = sqlite3.connect(str(output))
        try:
            # The file is new and is removed if anything fails, so there is no
            # need to wait for the disk after every statement.
            conn.execute("PRAGMA synchronous = OFF")
            fill(conn)
            conn.commit()
        finally:
            conn.close()
    except BaseException:
        output.unlink()
        raise


class Change:
    """Changes inside a run folder that happen completely or not at all.

    Collect them with write, copy_tree and move, then call commit. Everything
    new is first written to a hidden place in the run folder. Only then are
    files moved into place, and if one move fails (a file is open in another
    program, for example), the earlier ones are moved back.
    """

    def __init__(self, run: Path, staging_in: Path) -> None:
        self._run = Path(run)
        self._staging_in = Path(staging_in)
        self._steps: List[Tuple[str, object, Path]] = []

    def write(self, relative: str, content: bytes) -> None:
        """Write a file, replacing it if it exists."""
        self._steps.append(("write", content, self._run / relative))

    def copy_tree(self, source: str, target: str) -> None:
        self._steps.append(("copy", self._run / source, self._run / target))

    def move(self, source: str, target: str) -> None:
        self._steps.append(("move", self._run / source, self._run / target))

    def make_folder(self, relative: str) -> None:
        self._steps.append(("folder", None, self._run / relative))

    def commit(self) -> None:
        undo: List[Callable[[], None]] = []
        try:
            staging = Path(tempfile.mkdtemp(prefix=".change-", dir=self._staging_in))
        except OSError as error:
            raise Refused(f"cannot write to {self._staging_in}: {error}") from None
        try:
            for number, (kind, source, _) in enumerate(self._steps):
                if kind == "write":
                    (staging / f"new{number}").write_bytes(source)
                elif kind == "copy":
                    shutil.copytree(source, staging / f"new{number}", symlinks=True)
            for number, (kind, source, target) in enumerate(self._steps):
                self._make_folders(target if kind == "folder" else target.parent, undo)
                if kind == "folder":
                    continue
                if kind == "write" and os.path.lexists(target):
                    self._rename(target, staging / f"old{number}", undo)
                elif os.path.lexists(target):
                    raise FileExistsError(f"already exists: {target}")
                self._rename(
                    source if kind == "move" else staging / f"new{number}", target, undo
                )
        except BaseException as error:
            for step in reversed(undo):
                step()
            if isinstance(error, (OSError, shutil.Error)):
                raise Refused(f"cannot write, nothing was changed: {error}") from None
            raise
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    @staticmethod
    def _rename(source: Path, target: Path, undo: List[Callable[[], None]]) -> None:
        os.rename(source, target)
        undo.append(lambda: os.rename(target, source))

    @staticmethod
    def _make_folders(folder: Path, undo: List[Callable[[], None]]) -> None:
        missing = []
        while not folder.exists():
            missing.append(folder)
            folder = folder.parent
        for path in reversed(missing):
            path.mkdir()
            undo.append(path.rmdir)
