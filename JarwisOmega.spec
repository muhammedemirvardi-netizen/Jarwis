# -*- mode: python ; coding: utf-8 -*-

import importlib.util

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules


BASE_DATAS = [
    ('index.html', '.'),
    ('index.css', '.'),
    ('app.js', '.'),
    ('hologram_globe.webm', '.'),
    ('hologram_globe.mp4', '.'),
]

BASE_HIDDENIMPORTS = [
    'main_link',
    'jarwis_core',
    'jarwis_voice',
    'settings_store',
    'chat_store',
    'capability_hub',
    'stt',
    'stt.service',
    'stt.hardware',
    'stt.recommendation',
    'stt.settings',
    'stt.downloads',
    'stt.engines',
    'stt.realtime',
    'win32com', 'win32com.client', 'pythoncom', 'pywintypes',
    'uvicorn', 'uvicorn.logging', 'uvicorn.loops', 'uvicorn.loops.auto',
    'uvicorn.protocols', 'uvicorn.protocols.http', 'uvicorn.protocols.http.auto',
    'uvicorn.protocols.websockets', 'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan', 'uvicorn.lifespan.on',
    'fastapi', 'starlette', 'websockets', 'wsproto', 'psutil', 'pydantic',
]

OPTIONAL_STT_IMPORTS = [
    'faster_whisper',
    'ctranslate2',
    'tokenizers',
    'av',
    'onnxruntime',
    'sounddevice',
    '_sounddevice_data',
    'cffi',
    'pycparser',
    'flatbuffers',
    'GPUtil',
    'huggingface_hub',
]

OPTIONAL_STT_COLLECT_PACKAGES = [
    'faster_whisper',
    'tokenizers',
    'av',
    '_sounddevice_data',
    'GPUtil',
]

OPTIONAL_STT_BINARY_PACKAGES = [
    'ctranslate2',
    'onnxruntime',
    'tokenizers',
    'av',
    '_sounddevice_data',
]

EXCLUDES = [
    'tkinter',
    '_tkinter',
    'tcl',
    'tk',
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
]


def available(package):
    return importlib.util.find_spec(package) is not None


hiddenimports = list(BASE_HIDDENIMPORTS)
datas = list(BASE_DATAS)
binaries = []

for package in OPTIONAL_STT_IMPORTS:
    if available(package):
        hiddenimports.append(package)

for package in OPTIONAL_STT_COLLECT_PACKAGES:
    if not available(package):
        continue
    hiddenimports += collect_submodules(package)
    datas += collect_data_files(package, include_py_files=False)
    binaries += collect_dynamic_libs(package)

for package in OPTIONAL_STT_BINARY_PACKAGES:
    if not available(package):
        continue
    datas += collect_data_files(package, include_py_files=False)
    binaries += collect_dynamic_libs(package)


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='JarwisOmega',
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
    name='JarwisOmega',
)
