"""Files attached to chat messages (what can be read: see `formats`). Pure logic, no Qt.

The text is taken out when the file is attached and stored with the message, so follow-up questions work
and the history does not depend on the original file. It is put in front of the user's question when the
history is sent to the model (`prompt`).
"""
from dataclasses import dataclass, replace
from pathlib import Path

from chata.chat.formats import BROKEN, ENCRYPTED, NO_TEXT, NOT_TEXT, TOO_BIG, DocumentError, extract

MAX_FILES = 4  # per message
MAX_CHARS = 40_000  # all files of one message together: roughly 10k tokens, which is slow to prefill on a small GPU


@dataclass(frozen=True)
class Document:
    name: str
    text: str
    truncated: bool = False  # only the beginning of the file is here


def read(path: str | Path) -> Document:
    """A file to attach to a message. Raises `DocumentError`."""
    text, cut = extract(path, MAX_CHARS)
    return Document(Path(path).name, text, cut)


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
