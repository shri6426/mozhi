# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files

datas = [
    ('mozhi/ui/check.svg', 'mozhi/ui'),
    ('mozhi/ui/check_dark.svg', 'mozhi/ui'),
    ('mozhi/ui/chevron_dark.svg', 'mozhi/ui'),
    ('mozhi/ui/chevron_light.svg', 'mozhi/ui'),
    ('mozhi/ui/mozhi.ico', 'mozhi/ui'),
    ('packaging/licenses', 'licenses'),
    ('LICENSE', '.'),
    ('THIRD_PARTY_NOTICES.md', '.'),
]
datas += collect_data_files('faster_whisper')


a = Analysis(
    ['packaging/mozhi_entry.py'],
    pathex=['.'],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Optional integrations that are not used by MOZHI's download/transcribe
    # path. PyInstaller's static analysis picks these up through tqdm's optional
    # pandas support and huggingface_hub's optional inference helpers; excluding
    # them keeps the portable bundle smaller and avoids shipping unused
    # third-party runtime libraries.
    excludes=[
        'pandas',
        'PIL',
        'pydantic',
        'pydantic_core',
        'aiohttp',
        'yarl',
        'multidict',
        'frozenlist',
        'propcache',
        'attr',
        'attrs',
        'itsdangerous',
        'markupsafe',
        'flask',
        'jinja2',
        'dateutil',
        'tzdata',
        'setuptools',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MOZHI',
    icon='mozhi/ui/mozhi.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='MOZHI',
)
