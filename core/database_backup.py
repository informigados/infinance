import os
import re
import shutil
import sqlite3
from contextlib import ExitStack, closing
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


def backup_installation(source, destination):
    """Snapshot all referenced databases and restore into a fresh data directory."""
    source = Path(source).resolve(strict=True)
    destination = Path(destination).resolve()
    if destination.is_relative_to(source):
        raise ValueError('Escolha um destino novo fora do diretório de origem.')
    main = Path('infinance.db')
    workspace_folder = Path('espacos')
    with ExitStack() as connections:
        primary = lock_database(source / main, connections)
        workspaces = []
        if primary.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'workspaces'").fetchone():
            for identifier, in primary.execute('SELECT id FROM workspaces ORDER BY id'):
                if not isinstance(identifier, str) or not re.fullmatch(r'[0-9a-f]{32}', identifier):
                    raise sqlite3.DatabaseError('Identificador inválido no cadastro de espaços.')
                relative = workspace_folder / f'{identifier}.db'
                lock_database(source / relative, connections)
                workspaces.append(relative)
        copied_paths = []
        destination.mkdir(mode=0o700)
        try:
            if workspaces:
                (destination / workspace_folder).mkdir(mode=0o700)
            for relative in [main, *workspaces]:
                target = backup_database(source / relative, destination / relative)
                copied_paths.append(target)
            for name in ('.infinance.secret', '.infinance-setup'):
                if (source / name).is_file():
                    target = destination / name
                    descriptor = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    copied_paths.append(target)
                    with os.fdopen(descriptor, 'wb') as output, (source / name).open('rb') as original:
                        shutil.copyfileobj(original, output)
        except BaseException:
            for path in reversed(copied_paths):
                path.unlink(missing_ok=True)
            if workspaces and (destination / workspace_folder).is_dir():
                (destination / workspace_folder).rmdir()
            destination.rmdir()
            raise
    return destination


def lock_database(path, connections):
    uri = path.resolve(strict=True).as_uri() + '?mode=rw'
    connection = connections.enter_context(closing(sqlite3.connect(uri, uri=True)))
    connection.execute('BEGIN IMMEDIATE')
    return connection
