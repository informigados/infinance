# -*- mode: python ; coding: utf-8 -*-
import json
import sys

from importlib.metadata import distributions
from pathlib import Path

root = Path(SPECPATH)
version = json.loads((root / 'package.json').read_text(encoding='utf-8'))['version']
datas = [(str(root / name), '.') for name in ('LICENSE', 'THIRD-PARTY.md', 'package.json')]
datas += [(str(root / name), name) for name in ('templates', 'static')]
datas.append((str(root / 'installer' / 'licenses'), 'licenses'))
for package in distributions():
    if package.metadata['Name'].lower().startswith(('pyside6', 'shiboken6')):
        for file in package.files or []:
            if '.dist-info/licenses/' in file.as_posix():
                datas.append((str(package.locate_file(file)), f'licenses/{file.parent}'))

a = Analysis(
    ['desktop.py'],
    datas=datas,
    excludes=['PySide6.QtWebEngineQuick'],
)
a.datas = [
    entry for entry in a.datas
    if not entry[0].endswith(('.debug.pak', '.debug.bin'))
]
pyz = PYZ(a.pure)
icon = root / 'installer' / ('infinance.icns' if sys.platform == 'darwin' else 'infinance.ico')
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='INFinance',
    console=False,
    icon=str(icon) if sys.platform == 'win32' else None,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name='INFinance', upx=False)
if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='INFinance.app',
        icon=str(icon),
        bundle_identifier='br.com.informigados.infinance',
        version=version,
        info_plist={'CFBundleVersion': version},
    )
