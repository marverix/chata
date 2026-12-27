"""Files attached to chat messages (what can be read: see `formats`). Pure logic, no Qt.

The text is taken out when the file is attached and stored with the message, so follow-up questions work
and the history does not depend on the original file. A model that can call tools is only told what the
files are (`describe`) and reads them when it needs to (`read_part`): converting a file needs none of its
text, and a long prompt takes minutes on small hardware. A model without tools gets the text in front of
the user's question (`prompt`).
"""
import json
import mimetypes
from dataclasses import dataclass, replace
from pathlib import Path

from chata.chat.formats import BROKEN, ENCRYPTED, NO_TEXT, NOT_TEXT, TOO_BIG, DocumentError, extract
from chata.chat.pandoc import CONVERT

MAX_FILES = 4  # per message
MAX_CHARS = 40_000  # all files of one message together: roughly 10k tokens, which is slow to prefill on a small GPU
PART_CHARS = 8000  # one read: about 2k tokens
READ = "read_attachment"


@dataclass(frozen=True)
class Document:
    name: str
    text: str
    truncated: bool = False  # only the beginning of the file is here
    path: str = ""  # where it was attached from; converting it needs the file itself
    size: int = 0  # of the file, in bytes


def read(path: str | Path) -> Document:
    """A file to attach to a message. Raises `DocumentError`."""
    text, cut = extract(path, MAX_CHARS)
    return Document(Path(path).name, text, cut, str(Path(path).resolve()), Path(path).stat().st_size)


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


def prompt(question: str, files: list[dict], sent: set | None = None) -> str:
    """The user's message with the attached files (as stored: `Document` fields) put in front of it.

    `sent` collects the files already in the conversation: the same one attached again is only named, or every
    retry would add another copy to what the model has to read."""
    lines = ["The user attached these files.", ""]
    for f in files:
        if sent is not None:
            if (f["name"], f["text"]) in sent:
                lines += [f"--- file: {f['name']} (the same as above) ---", ""]
                continue
            sent.add((f["name"], f["text"]))
        lines += [f"--- file: {f['name']} ---", f["text"]]
        if f.get("truncated"):
            lines.append("[cut off here: the rest of the file is not included]")
        lines += [f"--- end of file: {f['name']} ---", ""]
    return "\n".join([*lines, question])


# --- for a model that can call tools ------------------------------------------
def parts(text: str) -> int:
    return max(1, -(-len(text) // PART_CHARS))


def describe(question: str, files: list[dict], converting: bool = False) -> str:
    """The user's message with what is known about the attached files, without their text."""
    lines = [f"The user attached these files. Their content is not shown here; call {READ} to see it, only if "
             "the request needs it."]
    if converting:
        lines.append(f"Converting a file to another format does not need its content: call {CONVERT} directly.")
    for f in files:
        kind = mimetypes.guess_type(f["name"])[0] or "unknown type"
        size = f", {f['size']} bytes" if f.get("size") else ""
        cut = ", only the beginning is available" if f.get("truncated") else ""
        lines.append(f"- {f['name']}: {kind}{size}, {len(f['text'])} characters of text{cut}")
    return "\n".join([*lines, "", question])


def definition() -> dict:
    """The OpenAI-style tool definition."""
    return {"type": "function", "function": {
        "name": READ,
        "description": "Read the text of a file the user attached. Long files come in parts: start with part 1 "
                       "and read on while you need more.",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "The name of the attached file."},
            "part": {"type": "integer", "description": "Which part, starting at 1."}},
            "required": ["name"]},
    }}


def arguments(raw: str | dict) -> dict:
    """A tool call's arguments (a JSON string or an object), cleaned."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    raw = raw if isinstance(raw, dict) else {}
    try:
        part = int(raw.get("part") or 1)
    except (TypeError, ValueError):
        part = 1
    return {"name": str(raw.get("name") or "").strip()[:500], "part": part}


def read_part(file: dict, part: int) -> str:
    """One part of an attached file (as stored), for the model."""
    total = parts(file["text"])
    if not 1 <= part <= total:
        return f"There is no part {part}: {file['name']} has {total}."
    text = file["text"][(part - 1) * PART_CHARS:part * PART_CHARS]
    if part < total:
        return f"{text}\n\n(Part {part} of {total}. Call {READ} with part={part + 1} to read on.)"
    return text + ("\n\n(The rest of the file is not available.)" if file.get("truncated") else "")
