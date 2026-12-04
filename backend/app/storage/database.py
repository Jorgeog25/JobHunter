import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Lock

from .migrations import MIGRATIONS

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "local_data" / "jobhunter.sqlite3"


class Database:
    def __init__(self, path: Path = DEFAULT_PATH) -> None:
        self.path = path
        self._initialized = False
        self._lock = Lock()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path, isolation_level=None, timeout=5)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            yield connection

    def initialize(self) -> None:
        with self._lock:
            if self._initialized:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                with connection:
                    version = connection.execute("PRAGMA user_version").fetchone()[0]
                    if version > len(MIGRATIONS):
                        raise sqlite3.DatabaseError("Unsupported database schema version.")
                    for index, statements in enumerate(MIGRATIONS[version:], start=version + 1):
                        for statement in statements:
                            connection.execute(statement)
                        connection.execute(f"PRAGMA user_version = {index}")
            self._initialized = True

    @contextmanager
    def transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        self.initialize()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            with connection:
                yield connection
