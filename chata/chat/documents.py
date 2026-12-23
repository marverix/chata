"""Text files, PDF and DOCX attached to chat messages. Pure logic, no Qt.

The text is taken out when the file is attached and stored with the message, so follow-up questions work
and the history does not depend on the original file. It is put in front of the user's question when the
history is sent to the model (`prompt`).
"""
import codecs
import zipfile
from dataclasses import dataclass, replace
from pathlib import Path
from xml.etree import ElementTree

from pypdf import PdfReader

MAX_FILES = 4  # per message
MAX_CHARS = 40_000  # all files of one message together: roughly 10k tokens, which is slow to prefill on a small GPU
MAX_BYTES = 20 * 1024 * 1024  # of a file, and of the XML inside a DOCX (a zip can hide a huge one)
_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# Why a file could not be read; the GUI turns these into sentences.
TOO_BIG = "too_big"
NOT_TEXT = "not_text"  # a format we do not read
ENCRYPTED = "encrypted"
NO_TEXT = "no_text"  # empty, or a scanned PDF
BROKEN = "broken"


class DocumentError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Document:
    name: str
    text: str
    truncated: bool = False  # only the beginning of the file is here


def _pdf(path: Path) -> tuple[str, bool]:
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocumentError(ENCRYPTED)
        parts, length = [], 0
        for page in reader.pages:
            if length > MAX_CHARS:  # no need to parse the rest
                return "\n\n".join(parts), True
            parts.append(page.extract_text().strip())
            length += len(parts[-1])
        return "\n\n".join(p for p in parts if p), False
    except DocumentError:
        raise
    except Exception as e:  # pypdf fails on damaged files in many ways
        raise DocumentError(BROKEN) from e


def _paragraph(node) -> str:
    pieces = {f"{_WORD}t": None, f"{_WORD}tab": "\t", f"{_WORD}br": "\n"}
    return "".join((n.text or "") if pieces[n.tag] is None else pieces[n.tag] for n in node.iter() if n.tag in pieces)


def _blocks(node):
    """The paragraphs and table rows under `node`, in reading order."""
    for child in node:
        if child.tag == f"{_WORD}p":
            yield _paragraph(child)
        elif child.tag == f"{_WORD}tr":
            yield " | ".join(" ".join(filter(None, _blocks(cell))) for cell in child.findall(f"{_WORD}tc"))
        else:  # body, tables, content controls...
            yield from _blocks(child)


def _docx(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as archive, archive.open("word/document.xml") as member:
            xml = member.read(MAX_BYTES + 1)
        if len(xml) > MAX_BYTES:
            raise DocumentError(TOO_BIG)
        return "\n".join(_blocks(ElementTree.fromstring(xml)))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
        raise DocumentError(BROKEN) from e


def _plain(path: Path) -> str:
    data = path.read_bytes()
    encoding = "utf-16" if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError as e:
        raise DocumentError(NOT_TEXT) from e
    if "\0" in text:
        raise DocumentError(NOT_TEXT)
    return text


def read(path: str | Path) -> Document:
    """The text of a file. Raises `DocumentError` when there is none to give."""
    path = Path(path)
    try:
        if path.stat().st_size > MAX_BYTES:
            raise DocumentError(TOO_BIG)
        cut = False
        match path.suffix.lower():
            case ".pdf":
                text, cut = _pdf(path)
            case ".docx":
                text = _docx(path)
            case _:
                text = _plain(path)
    except OSError as e:
        raise DocumentError(BROKEN) from e
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise DocumentError(NO_TEXT)
    return Document(path.name, text[:MAX_CHARS], cut or len(text) > MAX_CHARS)


def fit(documents: list[Document]) -> list[Document]:
    """Share `MAX_CHARS` between the files of a message: short ones stay whole, long ones split the rest."""
    left, result = MAX_CHARS, list(documents)
    by_length = sorted(range(len(documents)), key=lambda i: len(documents[i].text))
    for done, i in enumerate(by_length):
        share = left // (len(documents) - done)
        if len(documents[i].text) > share:
            result[i] = replace(documents[i], text=documents[i].text[:share], truncated=True)
        left -= len(result[i].text)
    return result


def prompt(question: str, files: list[dict]) -> str:
    """The user's message with the attached files (as stored: `Document` fields) put in front of it."""
    lines = ["The user attached these files.", ""]
    for f in files:
        lines += [f"--- file: {f['name']} ---", f["text"]]
        if f.get("truncated"):
            lines.append("[cut off here: the rest of the file is not included]")
        lines += [f"--- end of file: {f['name']} ---", ""]
    return "\n".join([*lines, question])
