# -*- mode: python ; coding: utf-8 -*-
import os

from PyInstaller.utils.hooks import collect_all

datas = [
    ('src/gui/assets', 'src/gui/assets'),
    ('README.md', '.'),
    ('USER_MANUAL.md', '.'),
    ('docs', 'docs'),
]

# Models are optional: a clean clone has none, and the pipeline then runs in
# heuristics-only degraded mode instead of failing the build.
if os.path.isdir('models'):
    datas.append(('models', 'models'))

binaries = []
hiddenimports = ['PySide6.QtSvg', 'PySide6.QtXml']

for package in ('magic', 'torch'):
    collected = collect_all(package)
    datas += collected[0]
    binaries += collected[1]
    hiddenimports += collected[2]


a = Analysis(
    ['src/app.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # CUDA payloads are not used on the default (CPU) path and add gigabytes.
    # Keep them only when the operator explicitly opts into a CUDA bundle.
    excludes=[] if os.getenv('ALLOW_CUDA_BUNDLE') == '1' else ['nvidia', 'triton', 'cupy', 'torch_tb_profiler'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='undeletion-ai',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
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
    name='undeletion-ai',
)
