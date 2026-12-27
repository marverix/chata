import datetime
import zipfile

import openpyxl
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
    assert documents.read(path) == documents.Document("notes.md", "Zażółć\ngęślą", path=str(path.resolve()), size=path.stat().st_size)


def test_utf16_text_file(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("zażółć", encoding="utf-16")
    assert documents.read(path).text == "zażółć"


@pytest.mark.parametrize("encoding", ["cp1250", "iso8859-2"])
def test_old_polish_encodings(tmp_path, encoding):
    text = "Zażółć gęślą jaźń. Śniło mi się, że płynę łódką przez źródło."
    (tmp_path / "old.txt").write_bytes(text.encode(encoding))
    assert documents.read(tmp_path / "old.txt").text == text


def make_odt(path, body: str):
    office, text, table = (f"urn:oasis:names:tc:opendocument:xmlns:{n}:1.0" for n in ("office", "text", "table"))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        z.writestr("content.xml", f'<office:document-content xmlns:office="{office}" xmlns:text="{text}" '
                   f'xmlns:table="{table}"><office:body><office:text>{body}</office:text></office:body>'
                   '</office:document-content>')


def test_odt(tmp_path):
    cell = lambda value: f"<table:table-cell><text:p>{value}</text:p></table:table-cell>"
    make_odt(tmp_path / "a.odt",
             "<text:tracked-changes><text:p>deleted</text:p></text:tracked-changes>"
             '<text:h>Offer</text:h><text:p>two<text:s text:c="2"/>spaces <text:span>and a span</text:span>'
             "<office:annotation><text:p>comment</text:p></office:annotation>, end</text:p>"
             f"<table:table><table:table-row>{cell('item')}{cell('price')}</table:table-row></table:table>")
    assert documents.read(tmp_path / "a.odt").text == "Offer\ntwo  spaces and a span, end\nitem | price"


def make_xlsx(path):
    book = openpyxl.Workbook()
    book.active.title = "Costs"
    book.active.append(["item", None, "price"])
    book.active.append(["flour", None, 4.5])
    book.active.append([datetime.date(2026, 3, 14)])
    book.create_sheet("Empty")
    book.save(path)


def test_xlsx(tmp_path):
    make_xlsx(tmp_path / "a.xlsx")
    assert documents.read(tmp_path / "a.xlsx").text == (
        "## Costs\nitem |  | price\nflour |  | 4.5\n2026-03-14\n## Empty")


def test_ods_with_repeated_cells(tmp_path):
    empty = '<table:table-cell table:number-columns-repeated="16384"/>'
    make_odt(tmp_path / "a.ods",
             '<table:table table:name="Costs"><table:table-row><table:table-cell><text:p>flour</text:p>'
             f'</table:table-cell>{empty}</table:table-row>'
             f'<table:table-row table:number-rows-repeated="1048576">{empty}</table:table-row></table:table>')
    assert documents.read(tmp_path / "a.ods").text == "## Costs\nflour"


def test_odp(tmp_path):
    draw = "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
    make_odt(tmp_path / "a.odp", f'<draw:page xmlns:draw="{draw}" draw:name="Intro"><draw:frame><draw:text-box>'
             "<text:p>Hello</text:p></draw:text-box></draw:frame></draw:page>")
    assert documents.read(tmp_path / "a.odp").text == "## Intro\nHello"


def test_pptx_slides_in_shown_order(tmp_path):
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    p = "http://schemas.openxmlformats.org/presentationml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(tmp_path / "a.pptx", "w") as z:
        z.writestr("ppt/presentation.xml", f'<p:presentation xmlns:p="{p}" xmlns:r="{r}"><p:sldIdLst>'
                   '<p:sldId id="256" r:id="b"/><p:sldId id="257" r:id="a"/></p:sldIdLst></p:presentation>')
        z.writestr("ppt/_rels/presentation.xml.rels", '<Relationships><Relationship Id="a" Target="slides/slide1.xml"/>'
                   '<Relationship Id="b" Target="/ppt/slides/slide2.xml"/></Relationships>')
        for number, text in ((1, "second"), (2, "first")):
            z.writestr(f"ppt/slides/slide{number}.xml",
                       f'<p:sld xmlns:p="{p}" xmlns:a="{a}"><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:sld>')
    assert documents.read(tmp_path / "a.pptx").text == "## 1\nfirst\n## 2\nsecond"


def test_rtf(tmp_path):
    (tmp_path / "a.rtf").write_bytes(rb"{\rtf1\ansi\ansicpg1250 {\b Za\'bf\'f3\'b3\'e6}\par g\u281?\u347?l\par}")
    assert documents.read(tmp_path / "a.rtf").text == "Zażółć\ngęśl"


@pytest.mark.parametrize("name", ["a.md", "a.adoc", "a.tex", "a.rst"])
def test_markup_is_plain_text(tmp_path, name):
    (tmp_path / name).write_text("= Title")
    assert documents.read(tmp_path / name).text == "= Title"


def test_format_is_recognised_without_the_extension(tmp_path):
    make_docx(tmp_path / "document", paragraph("from docx"))
    make_odt(tmp_path / "writer", "<text:p>from odt</text:p>")
    make_pdf(tmp_path / "scanned", "from pdf")
    make_xlsx(tmp_path / "sheet")
    assert "flour" in documents.read(tmp_path / "sheet").text
    with zipfile.ZipFile(tmp_path / "archive.zip", "w") as z:
        z.writestr("a.txt", "x")
    assert documents.read(tmp_path / "document").text == "from docx"
    assert documents.read(tmp_path / "writer").text == "from odt"
    assert documents.read(tmp_path / "scanned").text == "from pdf"
    assert reason(tmp_path / "archive.zip") == documents.NOT_TEXT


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
    (tmp_path / "empty.txt").write_text("  \n")
    (tmp_path / "bad.pdf").write_text("not a pdf")
    (tmp_path / "bad.docx").write_text("not a zip")
    make_pdf(tmp_path / "scan.pdf", None)
    assert reason(tmp_path / "bin.dat") == documents.NOT_TEXT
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


def test_a_file_attached_again_is_not_repeated_in_the_conversation():
    stored, sent = [{"name": "a.md", "text": "long text"}], set()
    assert documents.prompt("q", stored, sent).count("long text") == 1
    again = documents.prompt("q", stored, sent)
    assert "long text" not in again and "a.md" in again
    assert "new text" in documents.prompt("q", [{"name": "a.md", "text": "new text"}], sent)  # it has changed


def test_a_model_with_tools_gets_a_description_and_reads_in_parts():
    text = "a" * documents.PART_CHARS + "the end"
    stored = {"name": "notes.md", "text": text, "size": 9000}
    told = documents.describe("Convert it", [stored])
    assert "notes.md" in told and "9000 bytes" in told and "8007 characters" in told and told.endswith("Convert it")
    assert "aaaa" not in told and len(told) < 400
    assert documents.read_part(stored, 1).startswith("aaaa") and "part=2" in documents.read_part(stored, 1)
    assert documents.read_part(stored, 2) == "the end"
    assert "has 2" in documents.read_part(stored, 3)
    assert documents.arguments('{"name": " notes.md ", "part": "x"}') == {"name": "notes.md", "part": 1}
