# PyInstaller spec — freezes the Mesh Share backend into a self-contained folder
# (dist/meshshare-server/) that ships inside the Electron installer, so end users never
# install Python. Build from apps/server with:
#
#   uv run pyinstaller packaging/meshshare-server.spec --noconfirm
#
# The built React app (apps/web/dist) is copied into dist/meshshare-server/web afterwards
# by the desktop `package` pipeline, so the frozen backend can serve the UI to LAN browsers.

from PyInstaller.utils.hooks import collect_submodules

hidden_imports = [
    *collect_submodules("uvicorn"),
    *collect_submodules("app"),
    *collect_submodules("zeroconf"),
    "argon2",
]

a = Analysis(
    ["../app/__main__.py"],
    pathex=[".."],
    binaries=[],
    datas=[],
    hiddenimports=hidden_imports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="meshshare-server",
    console=True,  # logs go to the pipe the desktop shell reads
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="meshshare-server",
)
