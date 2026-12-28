"""Publish the verified build assets, safely resuming an existing draft."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path


STABLE_TAG = re.compile(r'v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)')


def gh(*arguments):
    return subprocess.run(
        ['gh', *arguments], check=True, text=True, encoding='utf-8', stdout=subprocess.PIPE,
    ).stdout


def stable_version(tag):
    match = STABLE_TAG.fullmatch(tag)
    return tuple(map(int, match.groups())) if match else None


def missing_assets(release, expected):
    current = {asset['name']: asset for asset in release['assets']}
    unexpected = current.keys() - expected.keys()
    if unexpected:
        raise ValueError(f'A release tem arquivos inesperados: {", ".join(sorted(unexpected))}.')
    missing = expected.keys() - current.keys()
    for name, asset in current.items():
        if release['draft'] and asset.get('state') == 'starter':
            missing.add(name)
            continue
        if asset.get('state') != 'uploaded' or asset.get('digest') != expected[name]:
            raise ValueError(f'O arquivo existente {name} diverge do pacote validado.')
    return sorted(missing)


def find_release(repository, tag):
    pages = json.loads(gh('api', '--paginate', '--slurp', f'repos/{repository}/releases?per_page=100'))
    return next(
        (release for page in pages for release in page if release['tag_name'] == tag), None,
    )


def latest_flag(repository, version):
    # The API returns 404 when there is no published latest release.
    response = subprocess.run(
        ['gh', 'api', f'repos/{repository}/releases/latest'],
        capture_output=True, text=True, encoding='utf-8',
    )
    if response.returncode:
        if '(HTTP 404)' in response.stderr:
            return '--latest'
        raise RuntimeError(f'Não foi possível verificar a release mais recente: {response.stderr.strip()}')
    latest = stable_version(json.loads(response.stdout)['tag_name'])
    return '--latest' if latest is not None and version >= latest else '--latest=false'


def publish(repository, tag, assets, notes):
    version = stable_version(tag)
    if version is None:
        raise ValueError('A publicação exige uma tag estável.')
    files = {path.name: path for path in assets.iterdir()}
    expected = {}
    for name, path in files.items():
        with path.open('rb') as source:
            expected[name] = f'sha256:{hashlib.file_digest(source, "sha256").hexdigest()}'
    if len(expected) != 5 or 'SHA256SUMS.txt' not in expected:
        raise ValueError('A publicação exige os quatro instaladores e o manifesto verificado.')

    release = find_release(repository, tag)
    if release is None:
        gh('release', 'create', tag, '--repo', repository, '--verify-tag', '--draft',
           '--title', f'INFinance {tag.removeprefix("v")}', '--notes-file', str(notes))
        release = find_release(repository, tag)

    if release is None or release['prerelease'] or release['tag_name'] != tag:
        raise ValueError('A release existente não corresponde à publicação estável solicitada.')
    missing = missing_assets(release, expected)
    if not release['draft']:
        if missing:
            raise ValueError(f'A release já publicada está incompleta: {", ".join(missing)}.')
        print(f'{tag} já está publicada com todos os arquivos verificados.')
        return
    if missing:
        gh('release', 'upload', tag, '--repo', repository, '--clobber', *(str(files[name]) for name in missing))
    release = json.loads(gh('api', f'repos/{repository}/releases/{release["id"]}'))
    if not release['draft'] or missing_assets(release, expected):
        raise ValueError('O rascunho não está pronto para publicação.')
    gh('release', 'edit', tag, '--repo', repository, '--draft=false', latest_flag(repository, version))
    print(f'{tag} publicada com os quatro instaladores e o manifesto verificado.')


if __name__ == '__main__':
    publish(sys.argv[1], sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
