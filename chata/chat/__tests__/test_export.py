import pytest

from chata.chat import export, formats

TEXT = """# Offer

Price: **4200 EUR**, *valid* until `14 March`.
Second line.

- one
    - nested
- two

1. first

| item | price |
|---|---|
| flour | 4 |

```
code  here
```
"""


@pytest.mark.parametrize("suffix", [".docx", ".odt"])
def test_markdown_document_reads_back(tmp_path, suffix):
    path = tmp_path / f"a{suffix}"
    export.write(path, export.Proposal(path.name, TEXT, markdown=True))
    text = formats.extract(path, 10_000)[0]
    for part in ("Offer", "Price: 4200 EUR, valid until 14 March.\nSecond line.", "nested", "two", "first",
                 "flour | 4", "code  here"):
        assert part in text
    assert "**" not in text and "|---" not in text


@pytest.mark.parametrize("suffix", [".docx", ".odt", ".txt", ".md"])
def test_plain_text_keeps_every_line(tmp_path, suffix):
    poem = "  Zażółć *gęślą*\n# nie nagłówek\n\n\tjaźń <&>   koniec"
    path = tmp_path / f"a{suffix}"
    export.write(path, export.Proposal(path.name, poem, markdown=False))
    assert formats.extract(path, 1000)[0] == poem.strip()


def test_control_characters_do_not_break_the_file(tmp_path):
    export.write(tmp_path / "a.docx", export.Proposal("a.docx", "page\x0cbreak\x00", markdown=False))
    assert formats.extract(tmp_path / "a.docx", 100)[0] == "pagebreak"


@pytest.mark.parametrize("given, safe", [
    ("report.docx", "report.docx"), ("../../etc/passwd", "passwd.docx"), ("C:\\x\\Plan.ODT", "Plan.odt"),
    (".bashrc", "bashrc.docx"), ("run.sh", "run.docx"), ("", "document.docx"), ("a:b?.md", "a b.md"),
])
def test_safe_name(given, safe):
    assert export.safe_name(given) == safe


def test_unused_never_overwrites(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "a (2).txt").write_text("x")
    assert export.unused(tmp_path / "a.txt") == tmp_path / "a (3).txt"


def test_arguments():
    assert export.arguments('{"filename": "a.docx", "content": 5}') == {"filename": "a.docx", "content": "5", "copy_of": ""}
    assert export.arguments("not json")["filename"] == ""
