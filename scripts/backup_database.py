"""Create a verified snapshot, or copy a verified backup to a new database path."""

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.database_backup import backup_database, backup_installation


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Copia e verifica os dados do INFinance para um destino novo.')
    parser.add_argument('--installation', action='store_true',
                        help='Copia o diretório de dados completo. Encerre o INFinance antes da operação.')
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    copy = backup_installation if args.installation else backup_database
    try:
        print(copy(args.source, args.destination))
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f'Falha no backup: {exc}\n')
