"""Creating output files without overwriting anything."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Callable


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
            fill(conn)
            conn.commit()
        finally:
            conn.close()
    except BaseException:
        output.unlink()
        raise
