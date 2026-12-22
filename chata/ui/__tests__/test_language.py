from PySide6.QtCore import QCoreApplication

from chata.ui import language


def test_languages_are_discovered_from_qm_files():
    codes = [c for c, _ in language.available()]
    assert codes[0] == "en_US" and "pl" in codes


def test_polish_translation_installs():
    app = QCoreApplication.instance() or QCoreApplication([])
    language.install(app, "pl")
    assert QCoreApplication.translate("ModelsPage", "Cancel") == "Anuluj"
