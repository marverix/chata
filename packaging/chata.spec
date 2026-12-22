# Build: uv run --group build pyinstaller --noconfirm packaging/chata.spec
# One folder, not one file: the app starts the server and the downloader as child processes of itself,
# and a one-file build would unpack its (very large) OpenVINO libraries again for every one of them.
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas, binaries, hiddenimports = [("../chata/i18n", "chata/i18n"), ("../chata/assets", "chata/assets")], [], []
for package in ("openvino", "openvino_genai", "openvino_tokenizers"):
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
COLLECT(exe, analysis.binaries, analysis.datas, name="chata")
