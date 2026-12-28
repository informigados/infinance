"""Validate installers against the published 1.4.1 packages in disposable runners."""

import argparse
import configparser
import hashlib
import os
import plistlib
import secrets
import shutil
import shlex
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.request import urlopen


PREVIOUS_RELEASE = 'https://github.com/informigados/infinance/releases/download/v1.4.1'
PREVIOUS_PACKAGES = {
    'windows-x64': ('INFinance-Setup.exe', '27ee442ad6aa09e650b16f3d32cccca70f9bd355012a89d6a6f9cd9e9e084eff'),
    'linux-amd64': ('INFinance-1.4.1-amd64.deb', '2c0574bc20b2193bbccdbaff759f56956ddc66b1fb5b5e26e2f66f12ce2e0eab'),
    'macos-x64': ('INFinance-macos-x64.dmg', 'd5a5389dbdf0106e509d0a9e8ad09d9d7ed3de26d3fb948f5caf1535acfed2a4'),
    'macos-arm64': ('INFinance-macos-arm64.dmg', '74f04e2e6d85da721ec119a8e53f08d10a3ae1869395fbb2c649441c27ca15c4'),
}
EMAIL = 'upgrade@example.test'
CLIENT = 'Cliente Exemplo PF'


def download_previous(target, directory):
    name, _ = PREVIOUS_PACKAGES[target]
    directory.mkdir(parents=True, exist_ok=True)
    package = directory / name
    with urlopen(f'{PREVIOUS_RELEASE}/{name}', timeout=60) as response, package.open('wb') as output:
        shutil.copyfileobj(response, output)
    verify_previous(target, package)
    print(package)


def verify_previous(target, package):
    with package.open('rb') as source:
        digest = hashlib.file_digest(source, 'sha256').hexdigest()
    if digest != PREVIOUS_PACKAGES[target][1]:
        raise ValueError('O instalador de referência diverge do SHA-256 da release 1.4.1.')


def run(*arguments, env=None, timeout=300):
    subprocess.run(arguments, check=True, env=env, timeout=timeout)


def database_snapshot(data_dir):
    database = (data_dir / 'infinance.db').as_uri()
    with closing(sqlite3.connect(f'{database}?mode=ro', uri=True)) as db:
        if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
            raise RuntimeError('A base do teste de atualização falhou na verificação de integridade.')
        user = db.execute(
            'SELECT id, username, email, role FROM users WHERE email = ?', (EMAIL,),
        ).fetchone()
        clients = db.execute('SELECT id, name, person_type FROM clients ORDER BY id').fetchall()
        expenses = db.execute(
            'SELECT id, description, COALESCE(amount_cents, ROUND(amount * 100)) FROM expenses ORDER BY id',
        ).fetchall()
    if not user or not expenses or not any(row[1] == CLIENT for row in clients):
        raise RuntimeError('A base não contém a conta e os registros esperados do cenário de atualização.')
    return user, clients, expenses


def smoke(command, data_dir, *, password=None, bootstrap=False, launcher=(), settings=None):
    environment = os.environ.copy()
    for key in ('INFINANCE_ADMIN_USER', 'INFINANCE_ADMIN_EMAIL', 'INFINANCE_ADMIN_PASSWORD',
                'INFINANCE_DEMO', 'INFINANCE_SMOKE_EMAIL', 'INFINANCE_SMOKE_PASSWORD'):
        environment.pop(key, None)
    environment['INFINANCE_DATA_DIR'] = str(data_dir)
    environment.update(settings or {})
    if bootstrap:
        environment.update(INFINANCE_ADMIN_USER='upgrade-test', INFINANCE_ADMIN_EMAIL=EMAIL,
                           INFINANCE_ADMIN_PASSWORD=password, INFINANCE_DEMO='1')
    elif password:
        environment.update(INFINANCE_SMOKE_EMAIL=EMAIL, INFINANCE_SMOKE_PASSWORD=password)
    run(*launcher, command, '--smoke-test', env=environment, timeout=75)


def verify_upgrade(command, data, before, password, **options):
    smoke(command, data, password=password, **options)
    if database_snapshot(data) != before:
        raise RuntimeError('A atualização alterou os registros originais do cenário de teste.')


def test_windows(previous, current, version, work, password):
    import winreg

    installed = work / 'INFinance'
    data = work / 'perfil' / 'INFinance'
    settings = {'LOCALAPPDATA': str(data.parent), 'INFINANCE_DATA_DIR': ''}
    shortcut = Path(os.environ['APPDATA']) / 'Microsoft/Windows/Start Menu/Programs/INFinance.lnk'
    flags = ('/CURRENTUSER', '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', f'/DIR={installed}')
    executable = installed / 'INFinance.exe'
    uninstall_key = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\{BEB81A6F-3A2F-4A44-BB0E-45A364A2C2E0}_is1'
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, uninstall_key):
            raise RuntimeError('Use um perfil Windows descartável, sem uma instalação existente do INFinance.')
    except FileNotFoundError:
        pass
    if shortcut.exists():
        raise RuntimeError('Use um perfil Windows descartável, sem o atalho do INFinance.')
    uninstaller = installed / 'unins000.exe'
    try:
        run(previous, *flags)
        smoke(executable, data, password=password, bootstrap=True, settings=settings)
        before = database_snapshot(data)
        run(current, *flags)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, uninstall_key) as key:
            display_version, _ = winreg.QueryValueEx(key, 'DisplayVersion')
        if display_version != version:
            raise RuntimeError(f'O Windows registrou a versão {display_version}, esperada {version}.')
        if not shortcut.is_file():
            raise RuntimeError('A atualização não preservou o atalho do menu Iniciar.')
        verify_upgrade(executable, data, before, password, settings=settings)
    finally:
        if uninstaller.is_file():
            run(uninstaller, '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART')
    if executable.exists() or shortcut.exists() or database_snapshot(data) != before:
        raise RuntimeError('A desinstalação deixou arquivos do aplicativo ou modificou a base de teste.')


def test_linux(previous, current, version, work, password):
    import pwd

    if not Path('/.dockerenv').exists():
        raise RuntimeError('Execute o teste de instalação do Ubuntu em um contêiner descartável.')
    work.chmod(0o755)
    user = pwd.getpwnam('infinance-test')
    fresh, data = work / 'limpo', work / 'dados'
    for directory in (fresh, data):
        directory.mkdir(mode=0o700)
        os.chown(directory, user.pw_uid, user.pw_gid)
    settings = {'QTWEBENGINE_DISABLE_SANDBOX': '1', 'LIBGL_ALWAYS_SOFTWARE': '1'}
    account = ('runuser', '-u', user.pw_name, '--')
    launcher = (*account, 'xvfb-run', '-a')
    desktop_file = '/usr/share/applications/infinance.desktop'

    # This container starts without the Qt build dependencies of the packaging runner.
    run('apt-get', 'install', '-y', '--no-install-recommends', current)
    run('desktop-file-validate', desktop_file)
    entry = configparser.ConfigParser(interpolation=None)
    entry.read(desktop_file, encoding='utf-8')
    executable, = shlex.split(entry['Desktop Entry']['Exec'])
    smoke(executable, fresh, launcher=launcher, settings=settings)
    run('apt-get', 'remove', '-y', 'infinance')

    run('apt-get', 'install', '-y', '--no-install-recommends', previous)
    smoke(executable, data, password=password, bootstrap=True, launcher=launcher, settings=settings)
    before = database_snapshot(data)
    run('apt-get', 'install', '-y', '--no-install-recommends', current)
    installed_version = subprocess.check_output(
        ['dpkg-query', '-W', '-f=${Version}', 'infinance'], text=True,
    )
    if installed_version != version:
        raise RuntimeError(f'O dpkg registrou a versão {installed_version}, esperada {version}.')
    verify_upgrade(executable, data, before, password, launcher=launcher, settings=settings)
    verify_wayland(executable, data, before, password, account, settings, work, user)
    run('apt-get', 'remove', '-y', 'infinance')
    if Path(executable).exists() or database_snapshot(data) != before:
        raise RuntimeError('A remoção do pacote deixou o executável ou modificou a base de teste.')


def verify_wayland(executable, data, before, password, account, settings, work, user):
    # Install the compositor only after validating the package's dependencies with X11.
    run('apt-get', 'install', '-y', '--no-install-recommends', 'weston')
    runtime = work / 'wayland'
    runtime.mkdir(mode=0o700)
    os.chown(runtime, user.pw_uid, user.pw_gid)
    wayland = {**settings, 'XDG_RUNTIME_DIR': str(runtime), 'WAYLAND_DISPLAY': 'wayland-test',
               'QT_QPA_PLATFORM': 'wayland'}
    config = work / 'weston.ini'
    config.write_text('[core]\nbackend=headless\nrenderer=pixman\n', encoding='ascii')
    with subprocess.Popen(
        [*account, 'weston', f'--config={config}', '--socket=wayland-test', '--idle-time=0'],
        env={**os.environ, **wayland},
    ) as compositor:
        try:
            deadline = monotonic() + 15
            while not (runtime / 'wayland-test').is_socket():
                if compositor.poll() is not None or monotonic() >= deadline:
                    raise RuntimeError('O compositor Wayland não iniciou.')
                sleep(0.2)
            verify_upgrade(executable, data, before, password, launcher=account, settings=wayland)
        finally:
            if compositor.poll() is None:
                compositor.terminate()
                try:
                    compositor.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    compositor.kill()


def install_macos(image, installed, mount):
    mount.mkdir(exist_ok=True)
    run('hdiutil', 'attach', '-readonly', '-nobrowse', '-mountpoint', mount, image)
    try:
        run('ditto', mount / 'INFinance.app', installed)
    finally:
        run('hdiutil', 'detach', mount)


def test_macos(previous, current, version, work, password, architecture):
    installed = work / 'Applications' / 'INFinance.app'
    installed.parent.mkdir()
    mount = work / 'volume'
    data = work / 'dados'
    executable = installed / 'Contents' / 'MacOS' / 'INFinance'
    install_macos(previous, installed, mount)
    smoke(executable, data, password=password, bootstrap=True)
    before = database_snapshot(data)
    installed.rename(work / 'INFinance-anterior.app')
    install_macos(current, installed, mount)
    with (installed / 'Contents' / 'Info.plist').open('rb') as source:
        metadata = plistlib.load(source)
    for key in ('CFBundleShortVersionString', 'CFBundleVersion'):
        if metadata.get(key) != version:
            raise RuntimeError(f'{key} contém {metadata.get(key)!r}, versão esperada {version!r}.')
    run('lipo', executable, '-verify_arch', architecture)
    run('codesign', '--verify', '--deep', '--strict', installed)
    try:
        gatekeeper = subprocess.run(
            ['spctl', '--assess', '--type', 'execute', '--verbose', installed],
            capture_output=True, text=True, timeout=45,
        )
        print(f'Gatekeeper ({gatekeeper.returncode}): {gatekeeper.stderr.strip()}', flush=True)
    except subprocess.TimeoutExpired:
        print('A avaliação do Gatekeeper excedeu 45 segundos.', flush=True)
    verify_upgrade(executable, data, before, password)


def verify(target, previous, current, version):
    previous, current = previous.resolve(strict=True), current.resolve(strict=True)
    verify_previous(target, previous)
    password = secrets.token_urlsafe(24)
    with TemporaryDirectory(prefix='infinance-upgrade-') as folder:
        work = Path(folder).resolve()
        if target == 'windows-x64':
            test_windows(previous, current, version, work, password)
        elif target == 'linux-amd64':
            test_linux(previous, current, version, work, password)
        else:
            architecture = 'arm64' if target == 'macos-arm64' else 'x86_64'
            test_macos(previous, current, version, work, password, architecture)
    print(f'Atualização de 1.4.1 para {version} validada em {target}.')


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    download = commands.add_parser('download')
    download.add_argument('target', choices=PREVIOUS_PACKAGES)
    download.add_argument('directory', type=Path)
    test = commands.add_parser('test')
    test.add_argument('target', choices=PREVIOUS_PACKAGES)
    test.add_argument('previous', type=Path)
    test.add_argument('current', type=Path)
    test.add_argument('version')
    args = parser.parse_args()
    if args.command == 'download':
        download_previous(args.target, args.directory)
    else:
        verify(args.target, args.previous, args.current, args.version)


if __name__ == '__main__':
    main()
