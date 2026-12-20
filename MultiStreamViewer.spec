# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files

grpc_datas = collect_data_files('grpc')
tz_datas = collect_data_files('tzdata', includes=['zoneinfo/America/Los_Angeles'])

a = Analysis(
    ['src/main.py'],
    pathex=['src'],
    binaries=[],
    datas=[('public', 'public')] + grpc_datas + tz_datas,
    hiddenimports=[
        'server',
        'stream_list_pb2',
        'stream_list_pb2_grpc',
        'grpc',
        'google.protobuf',
        'google.protobuf.duration_pb2',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter',
        'unittest',
        'pydoc',
        'doctest',
        'test',
        'xmlrpc',
        'ftplib',
        'imaplib',
        'poplib',
        'smtplib',
        'telnetlib',
        'grpc_tools',
    ],
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MultiStreamViewer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/app.ico',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='MultiStreamViewer',
)
