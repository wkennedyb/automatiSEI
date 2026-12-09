# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

datas = [('automatiSEI-login.py', '.'), ('automatiSEI-busca_processos.py', '.'), ('automatiSEI-busca_acompanhamento.py', '.'), ('automatiSEI-download_zip.py', '.'), ('automatiSEI-download_pdf.py', '.'), ('processos_csv.py', '.'), ('sei_browser.py', '.')]
binaries = [
    (str(driver_exe), str(driver_exe.parent))
    for driver_exe in sorted(Path('drivers').rglob('msedgedriver.exe'))
] if Path('drivers').is_dir() else []
hiddenimports = ['processos_csv', 'sei_browser']
tmp_ret = collect_all('selenium')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('webdriver_manager')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['automatiSEI_gui.py'],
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
    name='AutomatiSEI',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
