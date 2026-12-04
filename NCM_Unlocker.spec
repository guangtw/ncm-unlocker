# -*- mode: python ; coding: utf-8 -*-
# NCM Unlocker 单体 exe 打包配置
# 构建: pyinstaller NCM_Unlocker.spec --noconfirm

block_cipher = None

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[
        # 内置 ffmpeg（拿到就能用，不依赖系统安装）
        ('bundle/ffmpeg.exe', '.'),
        # VC++ 运行时（全新 Windows 机器可能缺失，随包携带）
        (r'C:\Windows\System32\vcruntime140.dll', '.'),
        (r'C:\Windows\System32\vcruntime140_1.dll', '.'),
        (r'C:\Windows\System32\msvcp140.dll', '.'),
    ],
    datas=[
        ('web', 'web'),          # 前端静态资源
        ('app.ico', '.'),        # 图标（运行时备用）
    ],
    hiddenimports=[
        # pywebview 动态加载的平台模块（静态分析不可见）
        'webview.platforms.winforms',
        'webview.platforms.edgechromium',
        'webview.platforms.win32',
        'webview.platforms.mshtml',
        # pythonnet / clr
        'clr',
        'clr_loader',
        # pycryptodome（静态可见，保险起见）
        'Crypto.Cipher.AES',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 排除无关大模块，减小体积
        'matplotlib', 'scipy', 'pandas', 'numpy',
        'PyQt5', 'PyQt6', 'PySide2', 'PySide6',
        'tkinter.test', 'unittest',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='NCM Unlocker',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,            # 窗口化：无黑色控制台
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='app.ico',
)