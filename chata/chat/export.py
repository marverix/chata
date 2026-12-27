"""The documents a model may propose to the user: DOCX, ODT, Markdown and text. Pure logic, no Qt.

The model only names the document and supplies its text (or says which file to copy the text from); the app
shows it, and the user decides whether and where to save it.
"""
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from markdown_it import MarkdownIt

SAVE = "save_document"
MAX_SAVES = 2  # per answer
SUFFIXES = (".docx", ".odt", ".md", ".txt")
_NAME_CHARS = 100
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_NOT_XML = re.compile(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


@dataclass(frozen=True)
class Proposal:
    name: str  # a file name without folders, with one of SUFFIXES
    content: str
    markdown: bool  # else the text is kept line by line, as it is
    source: str = ""  # the file the text was copied from; empty: the model wrote it


def definition(copies: bool = True) -> dict:
    """The OpenAI-style tool definition. `copies`: offer to copy a file's text; not when there is a tool that
    converts files, which does it better."""
    properties = {
        "filename": {"type": "string", "description": "Name ending in .docx, .odt, .md or .txt."},
        "content": {"type": "string", "description": "The text of the new document, Markdown allowed."},
    }
    description = ("Make a new document file for the user (Word, OpenDocument, Markdown or text). The user sees it "
                   "first and chooses where to save it.")
    if copies:
        description += (" To convert or copy an existing file, ALWAYS give its name in copy_of and no content: "
                        "retyping a file introduces mistakes.")
        properties["copy_of"] = {"type": "string", "description": "An attached file or a file in the folder whose "
                                 "text becomes the document, unchanged."}
    return {"type": "function", "function": {
        "name": SAVE, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": ["filename"]},
    }}


def copy_hint(path: str) -> str:
    """Added to what a model reads from a file, or small models retype the file to convert it."""
    return f'\n\n(To turn this file into a document unchanged, call {SAVE} with copy_of="{path}" and no content.)'


def arguments(raw: str | dict) -> dict:
    """A tool call's arguments (a JSON string or an object), cleaned."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    raw = raw if isinstance(raw, dict) else {}
    return {k: str(raw.get(k) or "").strip() for k in ("filename", "content", "copy_of")}


def safe_name(name: str, suffixes: tuple[str, ...] = SUFFIXES) -> str:
    """A plain file name out of whatever the model wrote; .docx when it asked for no format we make."""
    name = _FORBIDDEN.sub(" ", name.replace("\\", "/").rsplit("/", 1)[-1]).strip(" .")
    suffix = Path(name).suffix.lower()
    stem = name[:-len(suffix)] if suffix else name
    return (stem[:_NAME_CHARS].strip(" .") or "document") + (suffix if suffix in suffixes else ".docx")


def unused(path: Path) -> Path:
    """`path`, or with a number added so that nothing is overwritten."""
    number, candidate = 2, path
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
        number += 1
    return candidate


# --- Markdown or plain text to blocks ------------------------------------------
@dataclass
class Run:
    text: str  # "\n" inside is a line break
    bold: bool = False
    italic: bool = False
    code: bool = False


@dataclass
class Block:
    kind: str  # "paragraph", "heading", "bullet", "number", "code" or "table"
    runs: list = None
    level: int = 0  # of a heading, or the depth of a list item
    rows: list = None  # of a table: lists of cells, each a list of runs


def _runs(inline) -> list[Run]:
    runs, bold, italic = [], 0, 0
    for t in inline.children or []:
        match t.type:
            case "strong_open":
                bold += 1
            case "strong_close":
                bold -= 1
            case "em_open":
                italic += 1
            case "em_close":
                italic -= 1
            case "softbreak" | "hardbreak":  # a poem or an address must keep its lines
                runs.append(Run("\n"))
            case "code_inline":
                runs.append(Run(t.content, bold > 0, italic > 0, code=True))
            case _ if t.content:
                runs.append(Run(t.content, bold > 0, italic > 0))
    return runs


def _markdown(text: str) -> list[Block]:
    blocks, lists, heading, row, table = [], [], 0, None, None
    for t in MarkdownIt("commonmark", {"html": False}).enable("table").parse(text):
        match t.type:
            case "bullet_list_open":
                lists.append("bullet")
            case "ordered_list_open":
                lists.append("number")
            case "bullet_list_close" | "ordered_list_close":
                lists.pop()
            case "heading_open":
                heading = int(t.tag[1])
            case "table_open":
                table = Block("table", rows=[])
            case "tr_open":
                row = []
            case "tr_close":
                table.rows.append(row)
            case "table_close":
                blocks.append(table)
                table = None
            case "fence" | "code_block":
                blocks.append(Block("code", [Run(t.content.rstrip("\n"), code=True)]))
            case "inline" if table is not None:
                row.append(_runs(t))
            case "inline" if heading:
                blocks.append(Block("heading", _runs(t), heading))
                heading = 0
            case "inline" if lists:
                blocks.append(Block(lists[-1], _runs(t), min(len(lists), 3)))
            case "inline":
                blocks.append(Block("paragraph", _runs(t)))
    return blocks


def _blocks(proposal: Proposal) -> list[Block]:
    text = _NOT_XML.sub("", proposal.content.replace("\r\n", "\n"))
    if proposal.markdown:
        return _markdown(text)
    return [Block("paragraph", [Run(line)]) for line in text.split("\n")]


# --- DOCX ------------------------------------------------------------------------
def _docx_runs(paragraph, runs: list[Run]) -> None:
    for r in runs:
        run = paragraph.add_run(r.text)  # turns "\n" and "\t" into breaks and tabs
        run.bold, run.italic = r.bold or None, r.italic or None
        if r.code:
            run.font.name = "Courier New"


def _docx(path: Path, blocks: list[Block]) -> None:
    doc = Document()
    for b in blocks:
        if b.kind == "table":
            table = doc.add_table(rows=len(b.rows), cols=max(map(len, b.rows)), style="Table Grid")
            for i, cells in enumerate(b.rows):
                for j, runs in enumerate(cells):
                    _docx_runs(table.cell(i, j).paragraphs[0], runs)
            continue
        if b.kind == "heading":
            style = f"Heading {b.level}"
        elif b.kind in ("bullet", "number"):
            style = ("List Bullet" if b.kind == "bullet" else "List Number") + (f" {b.level}" if b.level > 1 else "")
        else:
            style = None
        _docx_runs(doc.add_paragraph(style=style), b.runs)
    doc.save(path)


# --- ODT -------------------------------------------------------------------------
_NS = " ".join(f'xmlns:{p}="urn:oasis:names:tc:opendocument:xmlns:{n}:1.0"' for p, n in (
    ("office", "office"), ("text", "text"), ("table", "table"), ("style", "style"), ("fo", "xsl-fo-compatible")))


def _odt_text(text: str) -> str:
    """ODF collapses white space, so runs of spaces, tabs and line breaks are elements."""
    text = escape(text).replace("\n", "<text:line-break/>").replace("\t", "<text:tab/>")
    text = re.sub(r"  +", lambda m: f' <text:s text:c="{len(m[0]) - 1}"/>', text)
    return "<text:s/>" + text[1:] if text.startswith(" ") else text


def _odt_runs(runs: list[Run]) -> str:
    out = []
    for r in runs:
        style = "C" if r.code else {(True, True): "BI", (True, False): "B", (False, True): "I"}.get((r.bold, r.italic))
        text = _odt_text(r.text)
        out.append(f'<text:span text:style-name="{style}">{text}</text:span>' if style else text)
    return "".join(out)


def _odt_body(blocks: list[Block]) -> str:
    out, stack = [], []  # the list kinds that are open

    def close(depth: int) -> None:
        while len(stack) > depth:
            out.append("</text:list-item></text:list>")
            stack.pop()

    for b in blocks:
        if b.kind in ("bullet", "number"):
            close(b.level)
            if len(stack) == b.level and stack[-1] != b.kind:
                close(b.level - 1)
            if len(stack) == b.level:
                out.append("</text:list-item><text:list-item>")
            while len(stack) < b.level:
                out.append(f'<text:list text:style-name="L{b.kind}"><text:list-item>')
                stack.append(b.kind)
            out.append(f"<text:p>{_odt_runs(b.runs)}</text:p>")
            continue
        close(0)
        if b.kind == "heading":
            out.append(f'<text:h text:style-name="H{b.level}" text:outline-level="{b.level}">{_odt_runs(b.runs)}</text:h>')
        elif b.kind == "table":
            out.append(f'<table:table><table:table-column table:number-columns-repeated="{max(map(len, b.rows))}"/>')
            for cells in b.rows:
                out.append("<table:table-row>" + "".join(
                    f'<table:table-cell table:style-name="Cell"><text:p>{_odt_runs(c)}</text:p></table:table-cell>'
                    for c in cells) + "</table:table-row>")
            out.append("</table:table>")
        else:
            out.append(f"<text:p>{_odt_runs(b.runs)}</text:p>")
    close(0)
    return "".join(out)


def _odt_styles() -> str:
    def text_style(name: str, properties: str) -> str:
        return f'<style:style style:name="{name}" style:family="text"><style:text-properties {properties}/></style:style>'

    bold, italic = 'fo:font-weight="bold"', 'fo:font-style="italic"'
    styles = [text_style("B", bold), text_style("I", italic), text_style("BI", f"{bold} {italic}"),
              text_style("C", 'style:font-name="Courier New" fo:font-family="monospace"')]
    for level, size in enumerate((18, 16, 14, 13, 12, 12), 1):
        styles.append(f'<style:style style:name="H{level}" style:family="paragraph"><style:paragraph-properties '
                      f'fo:margin-top="0.4cm" fo:margin-bottom="0.2cm"/><style:text-properties {bold} '
                      f'fo:font-size="{size}pt"/></style:style>')
    styles.append('<style:style style:name="Cell" style:family="table-cell"><style:table-cell-properties '
                  'fo:border="0.5pt solid #000000" fo:padding="0.1cm"/></style:style>')
    for kind, tag, mark in (("bullet", "bullet", 'text:bullet-char="•"'), ("number", "number", 'style:num-format="1" style:num-suffix="."')):
        levels = "".join(
            f'<text:list-level-style-{tag} text:level="{n}" {mark}><style:list-level-properties '
            f'text:space-before="{0.6 * n}cm" text:min-label-width="0.6cm"/></text:list-level-style-{tag}>'
            for n in (1, 2, 3))
        styles.append(f'<text:list-style style:name="L{kind}">{levels}</text:list-style>')
    return "".join(styles)


def _odt(path: Path, blocks: list[Block]) -> None:
    kind = "application/vnd.oasis.opendocument.text"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", kind, compress_type=zipfile.ZIP_STORED)  # first and uncompressed, as ODF wants
        z.writestr("content.xml", f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {_NS} '
                   f'office:version="1.2"><office:automatic-styles>{_odt_styles()}</office:automatic-styles>'
                   f"<office:body><office:text>{_odt_body(blocks)}</office:text></office:body></office:document-content>")
        z.writestr("META-INF/manifest.xml", '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest '
                   'xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">'
                   f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{kind}"/>'
                   '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
                   "</manifest:manifest>")


def write(path: Path, proposal: Proposal) -> None:
    """Save it in the format of `path`'s suffix (one of SUFFIXES)."""
    match path.suffix.lower():
        case ".docx":
            _docx(path, _blocks(proposal))
        case ".odt":
            _odt(path, _blocks(proposal))
        case _:
            path.write_text(proposal.content.rstrip("\n") + "\n", encoding="utf-8")
