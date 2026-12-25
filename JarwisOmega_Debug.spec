# -*- mode: python ; coding: utf-8 -*-

import importlib.util

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules


BASE_DATAS = [
    ('index.html', '.'),
    ('index.css', '.'),
    ('app.js', '.'),
    ('mobile.html', '.'),
    ('mobile.css', '.'),
    ('mobile.js', '.'),
    ('automation_templates.json', '.'),
    ('hologram_globe.webm', '.'),
    ('hologram_globe.mp4', '.'),
    ('hologram_globe_mini.gif', '.'),
]

BASE_HIDDENIMPORTS = [
    'main_link', 'jarwis_core', 'jarwis_voice', 'settings_store', 'jarwis_services', 'ai_client', 'model_router', 'gpu_probe',
    'focus_manager', 'clipboard_manager', 'system_analyst', 'usage_tracker', 'game_session_tracker', 'gemini_live_agent',
    'google.genai', 'google.genai.types',
    'prompt_library', 'scratchpad_store', 'chat_store', 'screen_pilot', 'capability_hub',
    'stt', 'stt.service', 'stt.hardware', 'stt.recommendation', 'stt.settings', 'stt.downloads', 'stt.engines', 'stt.realtime',
    'uvicorn', 'fastapi', 'websockets', 'wsproto', 'psutil',
    'win32com', 'win32com.client', 'pythoncom', 'pywintypes', 'cryptography', 'cryptography.fernet',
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
    'huggingface_hub',
]

OPTIONAL_STT_COLLECT_PACKAGES = [
    'faster_whisper',
    'tokenizers',
    'av',
    '_sounddevice_data',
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
    name='JarwisOmega_Debug',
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
    name='JarwisOmega_Debug',
)
