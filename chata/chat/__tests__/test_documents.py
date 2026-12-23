import zipfile

import pytest

from chata.chat import documents

WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def make_docx(path, body: str):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{WORD}"><w:body>{body}</w:body></w:document>')


def paragraph(text: str) -> str:
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def make_pdf(path, text: str | None):
    stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET" if text else ""
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF"
    path.write_bytes(out.encode("latin-1"))


def reason(path) -> str:
    with pytest.raises(documents.DocumentError) as e:
        documents.read(path)
    return e.value.reason


def test_text_file(tmp_path):
    path = tmp_path / "notes.md"
    path.write_bytes("\ufeffZażółć\r\ngęślą\n".encode())
    assert documents.read(path) == documents.Document("notes.md", "Zażółć\ngęślą")


def test_utf16_text_file(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("zażółć", encoding="utf-16")
    assert documents.read(path).text == "zażółć"


def test_long_file_is_cut(tmp_path):
    path = tmp_path / "long.txt"
    path.write_text("a" * (documents.MAX_CHARS + 5))
    doc = documents.read(path)
    assert doc.truncated and len(doc.text) == documents.MAX_CHARS


def test_docx_paragraphs_and_tables(tmp_path):
    cell = lambda text: f"<w:tc>{paragraph(text)}</w:tc>"
    make_docx(tmp_path / "a.docx",
              paragraph("Offer") + f"<w:tbl><w:tr>{cell('item')}{cell('price')}</w:tr></w:tbl>" + paragraph("End"))
    assert documents.read(tmp_path / "a.docx").text == "Offer\nitem | price\nEnd"


def test_pdf(tmp_path):
    make_pdf(tmp_path / "a.pdf", "Deadline is 14 March")
    assert documents.read(tmp_path / "a.pdf").text == "Deadline is 14 March"


def test_files_that_cannot_be_read(tmp_path):
    (tmp_path / "bin.dat").write_bytes(b"\x00\x01\x02")
    (tmp_path / "latin.txt").write_bytes("zażółć".encode("cp1250"))
    (tmp_path / "empty.txt").write_text("  \n")
    (tmp_path / "bad.pdf").write_text("not a pdf")
    (tmp_path / "bad.docx").write_text("not a zip")
    make_pdf(tmp_path / "scan.pdf", None)
    assert reason(tmp_path / "bin.dat") == documents.NOT_TEXT
    assert reason(tmp_path / "latin.txt") == documents.NOT_TEXT
    assert reason(tmp_path / "empty.txt") == documents.NO_TEXT
    assert reason(tmp_path / "bad.pdf") == documents.BROKEN
    assert reason(tmp_path / "bad.docx") == documents.BROKEN
    assert reason(tmp_path / "scan.pdf") == documents.NO_TEXT
    assert reason(tmp_path / "missing.txt") == documents.BROKEN


def test_fit_keeps_short_files_whole():
    short = documents.Document("short", "s" * 10)
    long = documents.Document("long", "l" * documents.MAX_CHARS)
    fitted = documents.fit([long, short])
    assert fitted[1] == short
    assert fitted[0].truncated and len(fitted[0].text) == documents.MAX_CHARS - 10


def test_prompt_puts_the_question_last():
    text = documents.prompt("When?", [{"name": "a.txt", "text": "14 March", "truncated": True}])
    assert text.endswith("\nWhen?")
    assert "--- file: a.txt ---\n14 March\n[cut off here" in text
