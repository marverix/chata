"""Markdown and message text as HTML for the transcript (Qt rich text)."""
import html
import re

from PySide6.QtGui import QTextDocument

MUTED = "#6B6E73"  # 4.9:1 on the page background


def to_html(markdown: str) -> str:
    """Render Markdown with Qt's own parser and return just the body, so pieces can be stitched together."""
    doc = QTextDocument()
    doc.setMarkdown(markdown)
    page = doc.toHtml()
    body = re.search(r"<body[^>]*>(.*)</body>", page, re.S)
    return body.group(1) if body else page


def split_unfinished_line(text: str) -> tuple[str, str]:
    """(finished lines, the line still being written). Markdown is only safe to render for the first part:
    a half-written table row or list item otherwise shows up as an empty cell or bullet until it ends."""
    head, newline, tail = text.rpartition("\n")
    return (head + newline, tail) if newline else ("", text)


def streaming_html(text: str) -> str:
    """Markdown for the finished lines, the unfinished one as plain text underneath."""
    done, partial = split_unfinished_line(text)
    return (to_html(done) if done else "") + (plain(partial) if partial else "")


def plain(text: str, margin: int | None = None) -> str:
    """User text is shown as typed (no Markdown), with its line breaks."""
    spacing = "margin-top: 0;" if margin is None else f"margin: {margin}px;"
    return f'<p style="white-space: pre-wrap; {spacing}">{html.escape(text)}</p>'


def picture(thumbnail, caption: str) -> str:
    """An attached image in the transcript: its thumbnail, or the caption in muted text when the file is gone."""
    if thumbnail is None:
        return f'<span style="color: {MUTED};">▫ {html.escape(caption)}</span> '
    return f'<img src="{thumbnail.as_uri()}" width="120"> '
