# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all
import os
import customtkinter

# * Dapatkan path customtkinter secara dinamis
ctk_path = os.path.dirname(customtkinter.__file__)

raw_datas = [
    ('C:\\Users\\Pongo\\AppData\\Local\\Programs\\Python\\Python313\\tcl', 'tcl/'),
    ('Nexus/UI', 'Nexus/UI'),
    ('Nexus/Core', 'Nexus/Core'),
    ('Nexus/logo.png', 'Nexus/'),
    ('Nexus/logo.ico', 'Nexus/'),
    (ctk_path, 'customtkinter/'),
    ('music', 'music/'),
    ('Lyric', 'Lyric/'),
    ('video', 'video/'),
    ('cover_art_cache', 'cover_art_cache/')
]

optional_files = [
    'artist_cache.json',
    'nexus_settings.json',
    'nexus_playlist_cache.json',
    'nexus_play_history.json',
    'nexus_last_song.json'
]

datas = []
for src, dst in raw_datas:
    if os.path.exists(src):
        datas.append((src, dst))

for f_name in optional_files:
    if os.path.exists(f_name):
        datas.append((f_name, '.'))

binaries = [
    ('C:\\Users\\Pongo\\AppData\\Local\\Programs\\Python\\Python313\\DLLs\\tcl86t.dll', '.'), 
    ('C:\\Users\\Pongo\\AppData\\Local\\Programs\\Python\\Python313\\DLLs\\tk86t.dll', '.'), 
    ('C:\\Users\\Pongo\\AppData\\Local\\Programs\\Python\\Python313\\DLLs\\_tkinter.pyd', '.')
]

hiddenimports = ['customtkinter', 'darkdetect', '_tkinter', 'psutil', 'pygame', 'wmi', 'win32api', 'win32con', 'mutagen', 'win10toast', 'pyaudio', 'sounddevice', 'soundfile', 'cv2', 'numpy', 'PIL', 'PIL.Image', 'PIL.ImageTk', 'yt_dlp', 'subprocess']

# * Kumpulkan asset dari darkdetect
tmp_ret = collect_all('darkdetect')
datas += tmp_ret[0]
binaries += tmp_ret[1]
hiddenimports += tmp_ret[2]

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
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
    name='Nexus',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # Disable console on startup
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='Nexus/logo.ico',
)
