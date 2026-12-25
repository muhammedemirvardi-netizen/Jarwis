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
    ('jarwis_logo.svg', '.'),
    ('jarwis_logo.png', '.'),
    ('jarwis_logo.ico', '.'),
    ('hologram_globe.webm', '.'),
    ('hologram_globe.mp4', '.'),
    ('hologram_globe_mini.gif', '.'),
]

BASE_HIDDENIMPORTS = [
    'main_link',
    'model_router',
    'jarwis_core',
    'jarwis_voice',
    'settings_store',
    'jarwis_services',
    'ai_client',
    'gpu_probe',
    'focus_manager',
    'clipboard_manager',
    'system_analyst',
    'usage_tracker',
    'whatsapp_automation',
    'app_adapters',
    'gemini_live_agent',
    'google.genai',
    'google.genai.types',
    'automation_builder_v2',
    'browser_task_agent',
    'freeze_rescue',
    'knowledge_base',
    'living_jarvis',
    'owner_helper',
    'pc_health',
    'plugin_registry',
    'process_dependency_map',
    'rollback_manager',
    'smart_file_cleaner',
    'startup_optimizer',
    'task_chain_manager',
    'game_session_tracker',
    'prompt_library',
    'scratchpad_store',
    'chat_store',
    'screen_pilot',
    'capability_hub',
    'ultimate_status',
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
    'qrcode', 'PIL', 'PIL.Image', 'cryptography', 'cryptography.fernet',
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
    name='JarwisOmega',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    icon='jarwis_logo.ico',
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
