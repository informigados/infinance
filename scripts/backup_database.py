"""Create a verified snapshot, or copy a verified backup to a new database path."""

import argparse
import getpass
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.database_backup import backup_database, backup_installation
from core.encrypted_backup import create_encrypted_backup, restore_encrypted_backup


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Copia e verifica os dados do INFinance para um destino novo.')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--installation', action='store_true',
                        help='Copia o diretório de dados completo. Encerre o INFinance antes da operação.')
    modes.add_argument('--encrypt', action='store_true', help='Cria um arquivo de backup completo protegido por senha.')
    modes.add_argument('--decrypt', action='store_true', help='Restaura o backup criptografado em um diretório novo.')
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    try:
        if args.encrypt or args.decrypt:
            password = getpass.getpass('Senha do backup: ')
            if args.encrypt and password != getpass.getpass('Confirme a senha: '):
                raise ValueError('As senhas não conferem.')
            operation = create_encrypted_backup if args.encrypt else restore_encrypted_backup
            print(operation(args.source, args.destination, password))
        else:
            operation = backup_installation if args.installation else backup_database
            print(operation(args.source, args.destination))
    except (EOFError, OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f'Falha no backup: {exc}\n')
