# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['installer_bootstrap.py'],
    pathex=[],
    binaries=[],
    datas=[('build_installer_payload\\JarwisOmega_payload.zip', '.')],
    hiddenimports=['pythoncom', 'win32com', 'win32com.client', 'pywintypes'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'PyQt6',
        'fastapi',
        'uvicorn',
        'torch',
        'torchaudio',
        'torchvision',
        'transformers',
        'tensorflow',
        'sklearn',
        'pandas',
        'pyarrow',
        'matplotlib',
        'IPython',
        'jupyter',
    ],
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
    name='JarwisOmega_Setup',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    icon='jarwis_logo.ico',
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
