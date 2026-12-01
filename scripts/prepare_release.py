"""Verify the four tested desktop artifacts and prepare release notes and checksums."""

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path


def prepare(tag, source, destination):
    version = json.loads(Path('package.json').read_text(encoding='utf-8'))['version']
    if tag != f'v{version}' or not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise ValueError('A tag precisa corresponder à versão publicada em package.json.')
    history = Path('CHANGELOG.md').read_text(encoding='utf-8').splitlines()
    heading = next((index for index, line in enumerate(history) if line.startswith('## ')), None)
    if heading is None or history[heading] != f'## {version}':
        raise ValueError('O changelog precisa começar pelas notas da versão publicada.')
    notes = []
    for line in history[heading + 1:]:
        if line.startswith('## '):
            break
        notes.append(line)
    expected = {
        'windows-x64': 'INFinance-Setup.exe',
        'linux-amd64': f'INFinance-{version}-amd64.deb',
        'macos-x64': 'INFinance-macos-x64.dmg',
        'macos-arm64': 'INFinance-macos-arm64.dmg',
    }
    verified = []
    for platform, filename in expected.items():
        folder = source / f'INFinance-{platform}'
        artifact = folder / filename
        with artifact.open('rb') as contents:
            digest = hashlib.file_digest(contents, 'sha256').hexdigest()
        saved = (folder / 'SHA256SUMS.txt').read_text(encoding='ascii').strip()
        if saved != f'{digest}  {filename}':
            raise ValueError(f'Checksum inválido para {filename}.')
        verified.append((artifact, saved))
    destination.mkdir()
    for artifact, _ in verified:
        shutil.copyfile(artifact, destination / artifact.name)
    (destination / 'SHA256SUMS.txt').write_text('\n'.join(digest for _, digest in verified) + '\n', encoding='ascii')
    Path('release-notes.md').write_text('\n'.join(notes).strip() + '\n', encoding='utf-8')


if __name__ == '__main__':
    prepare(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
