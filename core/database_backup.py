import os
import sqlite3
from contextlib import closing
from pathlib import Path


def backup_database(source, destination):
    """Create and verify a consistent SQLite snapshot, including committed WAL data."""
    source = Path(source).resolve(strict=True)
    destination = Path(destination).resolve()
    descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    try:
        with closing(sqlite3.connect(f'{source.as_uri()}?mode=ro', uri=True)) as reader:
            with closing(sqlite3.connect(destination)) as writer:
                reader.backup(writer)
                if writer.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                    raise sqlite3.DatabaseError('A verificação de integridade do backup falhou.')
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination
