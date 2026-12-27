"""Read-only tools for one folder the user allowed: list, search, read in parts. Pure logic, no Qt.

Everything stays inside that folder: paths are resolved (so `..` and symbolic links cannot lead out) and
hidden files (`.env`, `.ssh`...) do not exist for the model.
"""
import json
import time
from pathlib import Path

from chata.chat import formats

PART_CHARS = 8000  # one read: about 2k tokens
MAX_STEPS = 6  # tool calls per answer
MAX_ANSWER_CHARS = 30_000  # of tool results per answer; then the model has to answer with what it has
MAX_ENTRIES = 200  # of a listing
MAX_MATCHES = 20  # lines a search returns
MAX_SEARCHED_FILES = 2000
SEARCH_SECONDS = 15  # PDFs are slow to parse; better a partial answer than a chat that hangs
_FILE_CHARS = 400_000  # of one file, for searching and reading

LIST, SEARCH, READ = "list_files", "search_files", "read_file"
NAMES = (LIST, SEARCH, READ)


_UNREADABLE = {
    formats.TOO_BIG: "The file is too large.",
    formats.NOT_TEXT: "This format cannot be read; it is not text or a supported document.",
    formats.ENCRYPTED: "The PDF is protected with a password.",
    formats.NO_TEXT: "There is no text in the file.",
}


class FolderError(Exception):
    """A readable reason for the model."""


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required}}}


def definitions() -> list[dict]:
    """OpenAI-style tool definitions."""
    path = {"type": "string", "description": "Path relative to the folder, for example \"reports/2026.pdf\"."}
    return [
        _tool(LIST, "List the files and subfolders in the user's folder on this computer.",
              {"path": {"type": "string", "description": "Subfolder to list; empty for the whole folder's top."}}, []),
        _tool(SEARCH, "Find files in the user's folder by words in their name or content. Use it before reading "
              "when you do not know which file has the answer.",
              {"query": {"type": "string", "description": "One to three words."}}, ["query"]),
        _tool(READ, "Read a text file or a document (PDF, Word, Excel, PowerPoint, OpenDocument, RTF) from the user's folder. Long files come in parts.",
              {"path": path, "part": {"type": "integer", "description": "Which part, starting at 1."}}, ["path"]),
    ]


def _inside(root: Path, relative: str) -> Path:
    root = root.resolve()
    target = (root / relative.strip().lstrip("/\\")).resolve()
    if not target.is_relative_to(root):
        raise FolderError("That path is outside the folder.")
    if any(part.startswith(".") for part in target.relative_to(root).parts):
        raise FolderError("Hidden files cannot be accessed.")
    return target


def _entries(root: Path, folder: Path) -> list[Path]:
    """The visible children of a folder, folders first. A link that leads outside is not there."""
    found = []
    for child in folder.iterdir():
        if child.name.startswith("."):
            continue
        try:
            _inside(root, str(child.relative_to(root)))
        except (FolderError, OSError, RuntimeError):
            continue
        if child.is_dir() or child.is_file():  # no pipes, sockets or devices
            found.append(child)
    return sorted(found, key=lambda p: (not p.is_dir(), p.name.lower()))


def _walk(root: Path):
    """Every visible file. Linked folders are not followed (they can loop)."""
    pending = [root]
    while pending:
        try:
            children = _entries(root, pending.pop(0))
        except OSError:
            continue
        pending += [c for c in children if c.is_dir() and not c.is_symlink()]
        yield from (c for c in children if c.is_file())


def list_files(root: Path, path: str = "") -> str:
    folder = _inside(root, path)
    if not folder.is_dir():
        raise FolderError("There is no such folder.")
    root = root.resolve()
    entries = _entries(root, folder)
    lines = []
    for entry in entries[:MAX_ENTRIES]:
        name = entry.relative_to(root).as_posix()
        lines.append(f"{name}/" if entry.is_dir() else f"{name} ({entry.stat().st_size} bytes)")
    if len(entries) > MAX_ENTRIES:
        lines.append(f"... and {len(entries) - MAX_ENTRIES} more")
    return "\n".join(lines) or "The folder is empty."


def search_files(root: Path, query: str) -> str:
    """Files holding all the words (in name or content), with some of the matching lines."""
    words = query.lower().split()
    if not words:
        raise FolderError("The query is empty.")
    root = root.resolve()
    results, deadline, complete = [], time.monotonic() + SEARCH_SECONDS, True
    for number, path in enumerate(_walk(root)):
        if number >= MAX_SEARCHED_FILES or time.monotonic() > deadline or len(results) >= MAX_MATCHES:
            complete = False
            break
        name = path.relative_to(root).as_posix()
        try:
            text, _ = formats.extract(path, _FILE_CHARS)
        except formats.DocumentError:
            text = ""  # its name can still match
        if not all(w in name.lower() or w in text.lower() for w in words):
            continue
        hits = []
        position = 0
        for line in text.splitlines(keepends=True):
            at = min((i for w in words if (i := line.lower().find(w)) >= 0), default=-1)
            if at >= 0:  # the part that holds the word, not the one where its (possibly long) line starts
                snippet = line[max(0, at - 60):at + 100].strip()
                hits.append(f"  part {(position + at) // PART_CHARS + 1}: {snippet}")
            position += len(line)
        results += [name, *hits[:3]]
    text = "\n".join(results) or "Nothing found."
    return text if complete else f"{text}\n(The search stopped early; not every file was looked at.)"


def read_file(root: Path, path: str, part: int = 1) -> str:
    target = _inside(root, path)
    if not target.is_file():
        raise FolderError("There is no such file.")
    try:
        text, cut = formats.extract(target, _FILE_CHARS)
    except formats.DocumentError as e:
        raise FolderError(_UNREADABLE.get(e.reason, "The file is damaged or cannot be opened.")) from e
    parts = max(1, -(-len(text) // PART_CHARS))
    if not 1 <= part <= parts:
        raise FolderError(f"The file has {parts} part(s).")
    body = text[(part - 1) * PART_CHARS:part * PART_CHARS]
    header = f"{path}, part {part} of {parts}" + (" (the file is longer than can be read)" if cut else "")
    more = f"\n\nCall {READ} with part={part + 1} for the rest." if part < parts else ""
    return f"{header}:\n\n{body}{more}"


def file_of(root: str | Path, path: str) -> Path:
    """Where a file of the folder is, for a tool that reads it itself."""
    target = _inside(Path(root), path)
    if not target.is_file():
        raise FolderError("There is no such file.")
    return target


def text_of(root: str | Path, path: str) -> tuple[str, bool]:
    """A whole file of the folder, for copying into a new document. (text, was it too long to get whole)"""
    target = file_of(root, path)
    try:
        return formats.extract(target, _FILE_CHARS)
    except formats.DocumentError as e:
        raise FolderError(_UNREADABLE.get(e.reason, "The file is damaged or cannot be opened.")) from e


def arguments(raw: str | dict) -> dict:
    """A tool call's arguments (a JSON string or an object), cleaned: `path`, `query`, `part`."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    raw = raw if isinstance(raw, dict) else {}
    text = {k: str(raw.get(k) or "").strip()[:500] for k in ("path", "query")}
    try:
        part = int(raw.get("part") or 1)
    except (TypeError, ValueError):
        part = 1
    return {**text, "part": part}


def run(root: str | Path, name: str, args: dict) -> tuple[str, str]:
    """(what the model reads, why it failed or "")."""
    root = Path(root)
    try:
        if not root.is_dir():
            raise FolderError("The folder is no longer there.")
        match name:
            case "list_files":
                return list_files(root, args["path"]), ""
            case "search_files":
                return search_files(root, args["query"]), ""
            case "read_file":
                return read_file(root, args["path"], args["part"]), ""
            case _:
                raise FolderError("There is no such tool.")
    except FolderError as e:
        return str(e), str(e)
    except (OSError, ValueError, RuntimeError):  # permissions, odd paths, link loops
        return "The file system refused.", "The file system refused."
