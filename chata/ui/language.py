"""UI languages: every `i18n/chata_<locale>.qm` file is a language; US English is the source text."""
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator

I18N_DIR = Path(__file__).resolve().parent.parent / "i18n"
SOURCE_LOCALE = "en_US"


def available() -> list[tuple[str, str]]:
    """(locale code, native name) for every shipped language."""
    codes = [SOURCE_LOCALE] + sorted(p.stem.removeprefix("chata_") for p in I18N_DIR.glob("chata_*.qm"))
    names = []
    for code in codes:
        name = QLocale(code).nativeLanguageName()
        names.append((code, name[:1].upper() + name[1:]))
    return names


def install(app: QCoreApplication, language: str) -> None:
    """Install translators for `language`; empty means follow the system locale."""
    locale = QLocale(language) if language else QLocale.system()
    for name, folder in (("qtbase", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)),
                         ("chata", str(I18N_DIR))):
        translator = QTranslator(app)
        if translator.load(locale, name, "_", folder):
            app.installTranslator(translator)
