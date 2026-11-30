"""Create a verified snapshot, or copy a verified backup to a new database path."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.database_backup import backup_database


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Copia e verifica um banco SQLite para um destino novo.')
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    print(backup_database(args.source, args.destination))
