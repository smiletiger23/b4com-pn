# -*- mode: python ; coding: utf-8 -*-


from pathlib import Path
from runpy import run_path
from PyInstaller.utils.win32.versioninfo import (
    VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct, VarFileInfo, VarStruct
)

version = run_path(str(Path(SPECPATH) / 'app_version.py'))['VERSION']
name = 'B4COM-PN-' + version
numbers = tuple(map(int, version.split('.')))
numbers += (0,) * (4 - len(numbers))
product = 'B4COM — Подбор PN ' + version
metadata = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers, fileType=1),
    kids=[
        StringFileInfo([StringTable('041904B0', [
            StringStruct('FileDescription', product),
            StringStruct('ProductName', product),
            StringStruct('FileVersion', version),
            StringStruct('ProductVersion', version),
            StringStruct('OriginalFilename', name + '.exe'),
            StringStruct('LegalCopyright', 'Смолихин Никита, 2026'),
        ])]),
        VarFileInfo([VarStruct('Translation', [1049, 1200])]),
    ]
)

a = Analysis(
    ['webapp.py'],
    pathex=['.pack/excel'],
    binaries=[],
    datas=[('index.html', '.'), ('static', 'static'),
           ('mpn_decoder/panel.html', 'mpn_decoder'), ('mpn_decoder/editor.js', 'mpn_decoder'), ('resources/catalog_aliases.json', 'resources')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=name,
    version=metadata,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['static/icon.ico'],
)
