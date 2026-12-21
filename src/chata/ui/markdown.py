"""Markdown and message blocks as HTML for the transcript (QTextBrowser rich text)."""
import html
import re

from PySide6.QtGui import QTextDocument

MUTED = "#8a8a8a"


def to_html(markdown: str) -> str:
    """Render Markdown with Qt's own parser and return just the body, so pieces can be stitched together."""
    doc = QTextDocument()
    doc.setMarkdown(markdown)
    page = doc.toHtml()
    body = re.search(r"<body[^>]*>(.*)</body>", page, re.S)
    return body.group(1) if body else page


def plain(text: str) -> str:
    """User text is shown as typed (no Markdown), with its line breaks."""
    return f'<p style="white-space: pre-wrap; margin-top: 0;">{html.escape(text)}</p>'


def thinking_block(key: str, thinking: str, label: str, expanded: bool) -> str:
    """A muted, collapsible block; the link toggles it (see ChatPage.anchor)."""
    arrow = "▾" if expanded else "▸"
    head = (f'<p style="margin: 2px 0;"><a href="think:{key}" style="color: {MUTED}; text-decoration: none;">'
            f"{arrow} {html.escape(label)}</a></p>")
    if not expanded or not thinking:
        return head
    return f'{head}<div style="color: {MUTED}; margin-left: 14px;">{to_html(thinking)}</div>'
