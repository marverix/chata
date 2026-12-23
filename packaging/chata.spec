# Build: uv run --group build pyinstaller --noconfirm packaging/chata.spec
# One folder, not one file: the app starts the server and the downloader as child processes of itself,
# and a one-file build would unpack its (very large) OpenVINO libraries again for every one of them.
import os
import sys
from importlib.util import find_spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

datas, binaries, hiddenimports = [("../chata/i18n", "chata/i18n"), ("../chata/assets", "chata/assets")], [], []
PACKAGES = ("openvino", "openvino_genai", "openvino_tokenizers")
if sys.platform == "darwin":  # before anything is collected, see macho.py
    sys.path.insert(0, SPECPATH)
    import macho

    for package in PACKAGES:
        print(f"repaired in {package}: {macho.repair(Path(find_spec(package).origin).parent)}")
for package in PACKAGES:
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden
# Started with `--chata-module`, so nothing imports them statically; uvicorn picks protocols by name.
hiddenimports += ["chata.server.__main__", "chata.server.api", "chata.models.fetch"] + collect_submodules("uvicorn")

analysis = Analysis(
    ["chata_entry.py"],
    pathex=[".."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest"],
)
exe = EXE(PYZ(analysis.pure), analysis.scripts, [], exclude_binaries=True, name="chata", console=False)
folder = COLLECT(exe, analysis.binaries, analysis.datas, name="chata")
if sys.platform == "darwin":  # an app bundle: notifications and the Dock expect one
    version = {}
    exec(open(os.path.join(SPECPATH, "..", "chata", "_version.py")).read(), version)
    BUNDLE(folder, name="Chata.app", bundle_identifier="io.github.marverix.chata",
           info_plist={"CFBundleShortVersionString": version["__version__"], "NSHighResolutionCapable": True,
                       "LSMinimumSystemVersion": "14.0"})
