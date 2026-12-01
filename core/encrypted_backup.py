"""Versioned AES-256-GCM backup of the complete local installation."""

import os
import re
import shutil
import tarfile
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from core.database_backup import backup_installation


MAGIC = b'INFINANCE-BACKUP\x01'
SALT_SIZE, NONCE_SIZE, TAG_SIZE = 16, 12, 16
HEADER_SIZE = len(MAGIC) + SALT_SIZE + NONCE_SIZE
BLOCK_SIZE = 1024 * 1024
MEMBER = re.compile(r'(?:infinance\.db|\.infinance\.secret|\.infinance-setup|espacos/[0-9a-f]{32}\.db)')


def cipher_for(password, header, tag=None):
    salt = header[len(MAGIC):len(MAGIC) + SALT_SIZE]
    key = Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password.encode('utf-8'))
    return Cipher(algorithms.AES(key), modes.GCM(header[-NONCE_SIZE:], tag))


@contextmanager
def private_file(path):
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, 'wb') as output:
            yield output
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def create_encrypted_backup(source, destination, password):
    if not 12 <= len(password) <= 256:
        raise ValueError('Escolha uma senha de backup de 12 a 256 caracteres.')
    source = Path(source).resolve(strict=True)
    destination = Path(destination).resolve()
    if destination.is_relative_to(source):
        raise ValueError('Escolha um arquivo de backup fora do diretório de dados.')
    header = MAGIC + os.urandom(SALT_SIZE) + os.urandom(NONCE_SIZE)
    cipher = cipher_for(password, header).encryptor()
    cipher.authenticate_additional_data(header)
    with TemporaryDirectory(prefix='infinance-backup-') as stage, TemporaryFile() as archive:
        snapshot = backup_installation(source, Path(stage) / 'snapshot')
        with tarfile.open(fileobj=archive, mode='w') as tar:
            for item in sorted(snapshot.rglob('*')):
                if item.is_file():
                    tar.add(item, arcname=item.relative_to(snapshot).as_posix(), recursive=False)
        archive.seek(0)
        with private_file(destination) as output:
            output.write(header)
            while block := archive.read(BLOCK_SIZE):
                output.write(cipher.update(block))
            output.write(cipher.finalize())
            output.write(cipher.tag)
    return destination


def authenticate_archive(source, archive, password):
    with Path(source).open('rb') as payload:
        size = os.fstat(payload.fileno()).st_size
        header = payload.read(HEADER_SIZE)
        if len(header) != HEADER_SIZE or not header.startswith(MAGIC) or size <= HEADER_SIZE + TAG_SIZE:
            raise ValueError('Arquivo de backup inválido ou de uma versão desconhecida.')
        payload.seek(-TAG_SIZE, os.SEEK_END)
        cipher = cipher_for(password, header, payload.read(TAG_SIZE)).decryptor()
        cipher.authenticate_additional_data(header)
        payload.seek(HEADER_SIZE)
        remaining = size - HEADER_SIZE - TAG_SIZE
        while remaining:
            block = payload.read(min(BLOCK_SIZE, remaining))
            if not block:
                raise ValueError('O arquivo de backup está incompleto.')
            remaining -= len(block)
            archive.write(cipher.update(block))
        try:
            archive.write(cipher.finalize())
        except InvalidTag:
            raise ValueError('Senha incorreta ou arquivo de backup alterado.') from None
    archive.seek(0)


def restore_encrypted_backup(source, destination, password):
    destination = Path(destination).resolve()
    if destination.exists():
        raise FileExistsError('Escolha um diretório de restauração novo.')
    with TemporaryFile() as archive, TemporaryDirectory(prefix='infinance-restore-') as stage:
        authenticate_archive(source, archive, password)
        snapshot = Path(stage)
        try:
            with tarfile.open(fileobj=archive, mode='r:') as tar:
                for member in tar:
                    if not member.isfile() or not MEMBER.fullmatch(member.name):
                        raise ValueError('O backup contém um item inesperado.')
                    target = snapshot / member.name
                    target.parent.mkdir(mode=0o700, exist_ok=True)
                    with tar.extractfile(member) as contents, private_file(target) as output:
                        shutil.copyfileobj(contents, output)
        except tarfile.TarError:
            raise ValueError('Estrutura do backup inválida.') from None
        return backup_installation(snapshot, destination)
