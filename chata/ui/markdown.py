"""Markdown and message blocks as HTML for the transcript (QTextBrowser rich text)."""
import html
import re

from PySide6.QtGui import QTextDocument

MUTED = "#6B6E73"  # 4.9:1 on the page background
BUBBLE = "#F1F0EA"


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


def user_bubble(text: str, pictures: str = "") -> str:
    """The user's message as a tinted block set in from the left. Qt rich text has no rounded corners."""
    shown = f'<p style="margin: 0 0 6px 0;">{pictures}</p>' if pictures else ""
    return (f'<table width="100%" cellspacing="0" cellpadding="0"><tr><td width="25%"></td>'
            f'<td bgcolor="{BUBBLE}" style="padding: 8px 14px;">{shown}{plain(text, margin=0)}</td></tr></table>'
            f'<p style="margin: 0;"></p>')


def thinking_block(key: str, thinking: str, label: str, expanded: bool, live: bool = False) -> str:
    """A muted, collapsible block; the link toggles it (see ChatPage.anchor)."""
    arrow = "▾" if expanded else "▸"
    head = (f'<p style="margin: 2px 0;"><a href="think:{key}" style="color: {MUTED}; text-decoration: none;">'
            f"{arrow} {html.escape(label)}</a></p>")
    if not expanded or not thinking:
        return head
    return f'{head}<div style="color: {MUTED}; margin-left: 14px;">{(streaming_html if live else to_html)(thinking)}</div>'
