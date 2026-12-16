# PyInstaller spec for Ssak Kimchi Capture
# Build with: pyinstaller build.spec
#
# bin/ffmpeg.exe 는 tools/ffmpeg-manifest.json 에 고정한 LGPL 빌드여야 한다.
# 없거나 다르거나 GPL 빌드면 여기서 빌드가 멈춘다. 준비는 tools/package.py 가 한다.

import os
import sys

block_cipher = None

_spec_dir = os.path.dirname(os.path.abspath(SPEC))
_ffmpeg_local = os.path.join(_spec_dir, 'bin', 'ffmpeg.exe')
sys.path.insert(0, os.path.join(_spec_dir, 'tools'))
from ffmpeg_guard import verify_ffmpeg
verify_ffmpeg(_ffmpeg_local)
_ffmpeg_binaries = [(_ffmpeg_local, 'bin')]

_assets_dir = os.path.join(_spec_dir, 'assets')
_asset_datas = [(_assets_dir, 'assets')] if os.path.isdir(_assets_dir) else []

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=_ffmpeg_binaries,
    datas=_asset_datas,
    hiddenimports=[
        'PySide6.QtSvg',
        'pynput.keyboard._win32',
        'pynput.mouse._win32',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
)

# 쓰지 않는 Qt 부품은 넣지 않는다. Qt Virtual Keyboard 는 GPL 전용(LGPL 아님)이라 배포할 수 없고,
# Qml/Quick 은 그 부품만 쓰며, Qt PDF 와 opengl32sw(Mesa)는 이 앱이 쓰지 않는다.
_DROP = ("qt6virtualkeyboard", "qtvirtualkeyboardplugin", "qt6qml", "qt6quick",
         "qt6pdf", "qpdf.dll", "opengl32sw")


def _keep(entry):
    return not os.path.basename(entry[0]).lower().startswith(_DROP)


a.binaries = [e for e in a.binaries if _keep(e)]
a.datas = [e for e in a.datas if _keep(e)]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='싹싹김치 캡처',
    version='version_info.txt',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=os.path.join(_assets_dir, 'brand', 'app.ico'),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name='싹싹김치 캡처',
)
