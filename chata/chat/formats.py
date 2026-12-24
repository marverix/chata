"""The text inside a file: plain text, PDF, RTF, Office (DOCX, XLSX, PPTX) and OpenDocument (ODT, ODS, ODP).
Used for attached files (`documents`) and by the folder tools (`folder`). Pure logic, no Qt.

Tables come out as one line per row with cells separated by "|"; sheets and slides get a heading.
"""
import codecs
import datetime
import posixpath
import zipfile
from contextlib import contextmanager
from pathlib import Path
from xml.etree import ElementTree

from charset_normalizer import from_bytes
from openpyxl import load_workbook
from pypdf import PdfReader
from striprtf.striprtf import rtf_to_text

MAX_BYTES = 20 * 1024 * 1024  # of a file, and of one XML file inside it (a zip can hide a huge one)
MAX_UNPACKED = 5 * MAX_BYTES  # of everything inside a spreadsheet or presentation
_REPEATS = 100  # an ODS can say "this cell, 16384 times"
_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_SLIDES = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_RELATION_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_ODF = "urn:oasis:names:tc:opendocument:xmlns:"
_ODF_TEXT = "{%stext:1.0}" % _ODF
_ODF_TABLE = "{%stable:1.0}" % _ODF
_ODF_DRAW = "{%sdrawing:1.0}" % _ODF
_ODF_NOTES = "{%soffice:1.0}annotation" % _ODF
# What old files that are not UTF-8 are likely written in. A shorter list makes the guess much better:
# Central European, Western, Cyrillic, Greek, Baltic.
_LEGACY = ["cp1250", "iso8859_2", "cp1252", "cp1251", "cp1253", "cp1257"]
_SAMPLE = 64 * 1024  # bytes the encoding is guessed from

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


def _pdf(path: Path, limit: int) -> tuple[str, bool]:
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocumentError(ENCRYPTED)
        parts, length = [], 0
        for page in reader.pages:
            if length > limit:  # no need to parse the rest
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


def _xml(path: Path, member_name: str):
    """One XML file out of a DOCX or ODT (both are zip archives)."""
    try:
        with zipfile.ZipFile(path) as archive, archive.open(member_name) as member:
            xml = member.read(MAX_BYTES + 1)
        if len(xml) > MAX_BYTES:
            raise DocumentError(TOO_BIG)
        return ElementTree.fromstring(xml)
    except (zipfile.BadZipFile, KeyError, RuntimeError, ElementTree.ParseError) as e:  # RuntimeError: encrypted
        raise DocumentError(BROKEN) from e


def _docx(path: Path) -> str:
    return "\n".join(_blocks(_xml(path, "word/document.xml")))


def _odf_inline(node) -> str:
    """The text of an ODF paragraph. Spaces, tabs and line breaks are elements of their own."""
    pieces = [node.text or ""]
    for child in node:
        if child.tag == f"{_ODF_TEXT}s":
            pieces.append(" " * min(int(child.get(f"{_ODF_TEXT}c", "1")), 100))
        elif child.tag == f"{_ODF_TEXT}tab":
            pieces.append("\t")
        elif child.tag == f"{_ODF_TEXT}line-break":
            pieces.append("\n")
        elif child.tag != _ODF_NOTES:  # comments are not part of the text
            pieces.append(_odf_inline(child))
        pieces.append(child.tail or "")
    return "".join(pieces)


def _row(cells: list[str]) -> str:
    while cells and not cells[-1]:
        cells.pop()
    return " | ".join(cells)


def _odf_blocks(node):
    for child in node:
        if child.tag in (f"{_ODF_TEXT}p", f"{_ODF_TEXT}h"):
            yield _odf_inline(child)
        elif child.tag == f"{_ODF_TABLE}table-row":
            cells = []
            for cell in child:
                repeated = int(cell.get(f"{_ODF_TABLE}number-columns-repeated", "1"))
                cells += [" ".join(filter(None, _odf_blocks(cell)))] * min(repeated, _REPEATS)
            if line := _row(cells):
                repeated = int(child.get(f"{_ODF_TABLE}number-rows-repeated", "1"))
                yield from [line] * min(repeated, _REPEATS)
        elif child.tag != f"{_ODF_TEXT}tracked-changes":  # holds what was deleted
            if child.tag == f"{_ODF_TABLE}table" and (name := child.get(f"{_ODF_TABLE}name")):
                yield f"## {name}"
            elif child.tag == f"{_ODF_DRAW}page":
                yield f"## {child.get(f'{_ODF_DRAW}name', '')}"
            yield from _odf_blocks(child)


def _odf(path: Path) -> str:
    """ODT, ODS and ODP keep their text the same way."""
    return "\n".join(_odf_blocks(_xml(path, "content.xml")))


def _slides(path: Path) -> list[str]:
    """The XML files of a PPTX's slides, in the order they are shown (their numbers need not follow it)."""
    relations = _xml(path, "ppt/_rels/presentation.xml.rels")
    targets = {r.get("Id"): r.get("Target", "") for r in relations}
    order = _xml(path, "ppt/presentation.xml").iter(f"{_SLIDES}sldId")
    return [posixpath.normpath(posixpath.join("ppt", targets.get(s.get(_RELATION_ID), ""))).lstrip("/")
            for s in order]


def _pptx(path: Path, limit: int) -> tuple[str, bool]:
    lines, length = [], 0
    for number, member in enumerate(_slides(path), 1):
        if length > limit:
            return "\n".join(lines), True
        slide = [f"## {number}"]
        for p in _xml(path, member).iter(f"{_DRAWING}p"):
            if text := "".join(t.text or "" for t in p.iter(f"{_DRAWING}t")):
                slide.append(text)
        lines += slide
        length += sum(map(len, slide))
    return "\n".join(lines), False


def _value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime.datetime) and value.time() == datetime.time():
        return value.date().isoformat()
    return str(value)


def _xlsx(path: Path, limit: int) -> tuple[str, bool]:
    """The values as last computed by the program that saved the file, not the formulas."""
    try:
        with zipfile.ZipFile(path) as archive:
            if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED:
                raise DocumentError(TOO_BIG)
        with path.open("rb") as f:  # openpyxl refuses a path without the extension
            book = load_workbook(f, read_only=True, data_only=True)
            lines, length = [], 0
            for sheet in book.worksheets:
                lines.append(f"## {sheet.title}")
                for row in sheet.iter_rows(values_only=True):
                    if line := _row([_value(v) for v in row]):
                        lines.append(line)
                        length += len(line)
                    if length > limit:
                        return "\n".join(lines), True
            return "\n".join(lines), False
    except DocumentError:
        raise
    except Exception as e:  # like pypdf, it fails on damaged files in many ways
        raise DocumentError(BROKEN) from e


def _rtf(path: Path) -> str:
    try:
        return rtf_to_text(path.read_bytes().decode("latin-1"), errors="replace")  # RTF escapes what is not ASCII
    except Exception as e:
        raise DocumentError(BROKEN) from e


def _plain(path: Path) -> str:
    data = path.read_bytes()
    try:
        if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            return data.decode("utf-16")
        # Text has next to no control bytes; this is what tells it from a picture or a program.
        controls = sum(data.count(bytes([b])) for b in range(32) if b not in b"\t\n\f\r\x1b")
        if b"\0" in data or controls > len(data) // 100:
            raise DocumentError(NOT_TEXT)
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        start = max(0, e.start - 1000)  # sample where the unusual bytes are
        guess = from_bytes(data[start:start + _SAMPLE], cp_isolation=_LEGACY).best()
        if guess is None:
            raise DocumentError(NOT_TEXT) from e
        return data.decode(guess.encoding, errors="replace")


_BY_SUFFIX = {
    ".pdf": "pdf", ".rtf": "rtf", ".docx": "docx", ".docm": "docx", ".xlsx": "xlsx", ".xlsm": "xlsx",
    ".pptx": "pptx", ".pptm": "pptx", ".odt": "odf", ".ods": "odf", ".odp": "odf",
}


def _kind(path: Path) -> str:
    """The format, from the name or else from what the file holds."""
    if kind := _BY_SUFFIX.get(path.suffix.lower()):
        return kind
    with path.open("rb") as f:
        head = f.read(8)
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"{\\rtf"):
        return "rtf"
    if not head.startswith(b"PK\x03\x04"):
        return "text"
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            for member, kind in (("word/document.xml", "docx"), ("xl/workbook.xml", "xlsx"),
                                 ("ppt/presentation.xml", "pptx")):
                if member in names:
                    return kind
            if "mimetype" in names:
                with archive.open("mimetype") as member:
                    if member.read(100).startswith(b"application/vnd.oasis.opendocument."):
                        return "odf"
    except (zipfile.BadZipFile, RuntimeError) as e:
        raise DocumentError(BROKEN) from e
    raise DocumentError(NOT_TEXT)


def extract(path: str | Path, limit: int) -> tuple[str, bool]:
    """(the text of a file, at most `limit` characters; was it cut). Raises `DocumentError` when there is
    none to give."""
    path = Path(path)
    try:
        if path.stat().st_size > MAX_BYTES:
            raise DocumentError(TOO_BIG)
        cut = False
        match _kind(path):
            case "pdf":
                text, cut = _pdf(path, limit)
            case "xlsx":
                text, cut = _xlsx(path, limit)
            case "pptx":
                text, cut = _pptx(path, limit)
            case "docx":
                text = _docx(path)
            case "odf":
                text = _odf(path)
            case "rtf":
                text = _rtf(path)
            case _:
                text = _plain(path)
    except OSError as e:
        raise DocumentError(BROKEN) from e
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise DocumentError(NO_TEXT)
    return text[:limit], cut or len(text) > limit
