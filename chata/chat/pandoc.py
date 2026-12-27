"""File conversion with pandoc: installing it on demand and running it. Pure logic, no Qt.

pandoc is not shipped with Chata. The user installs it from the Tools tab: one pinned release from the
project's GitHub page, checked against its SHA-256. The model never installs or runs anything itself; it can
only name a file it was given and the name of the result.
"""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from chata.chat import export, formats
from chata.core.paths import data_dir

CONVERT = "convert_file"
MAX_CONVERSIONS = 4  # per answer
VERSION = "3.15"
_RELEASE = f"https://github.com/jgm/pandoc/releases/download/{VERSION}/"
TIMEOUT = 60  # seconds for one conversion
_MEMORY = "512M"  # of pandoc's heap: a hostile file must not take the machine down


@dataclass(frozen=True)
class Asset:
    name: str
    size: int
    sha256: str


_ASSETS = {
    ("linux", "x86_64"): Asset(f"pandoc-{VERSION}-linux-amd64.tar.gz", 38867415,
                               "b1b952cf00581713d9141f571b1855bc40fc766061ea97e51bba6f48efa0ddac"),
    ("linux", "arm64"): Asset(f"pandoc-{VERSION}-linux-arm64.tar.gz", 41672664,
                              "715e5137b7594c243c4f5462ebae6d62d9d3f5bfa826f4ae833ade5e40a07052"),
    ("darwin", "arm64"): Asset(f"pandoc-{VERSION}-arm64-macOS.zip", 46507246,
                               "71b87dae3a842e217588afcc2a263562eed7e97c262b15793721d7a687f17903"),
    ("win32", "x86_64"): Asset(f"pandoc-{VERSION}-windows-x86_64.zip", 46261717,
                               "e2a4ef90759932b574f4e4afcf624b7f8b9b14cbba8744e86266a9096d351247"),
}
_MACHINES = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "arm64", "arm64": "arm64"}

# What can be written, by suffix.
OUTPUTS = {
    ".docx": "docx", ".odt": "odt", ".pptx": "pptx", ".epub": "epub", ".html": "html", ".md": "gfm",
    ".txt": "plain", ".rtf": "rtf", ".rst": "rst", ".adoc": "asciidoc", ".tex": "latex",
}
# What pandoc reads itself. Everything else (.txt, PDF, ODS...) goes in as its text, line by line.
_BINARY_INPUTS = {".docx": "docx", ".odt": "odt", ".rtf": "rtf", ".xlsx": "xlsx", ".pptx": "pptx", ".epub": "epub"}
_TEXT_INPUTS = {
    ".md": "markdown", ".markdown": "markdown", ".html": "html", ".htm": "html", ".csv": "csv", ".tsv": "tsv",
    ".rst": "rst", ".tex": "latex", ".org": "org", ".adoc": "asciidoc", ".typ": "typst", ".fb2": "fb2",
    ".ipynb": "ipynb",
}
_LAYOUT_LOST = (".pdf", ".ods", ".odp", ".docm", ".xlsm", ".pptm")  # documents pandoc cannot open


class PandocError(Exception):
    """A readable reason, for the model and the user."""


def asset() -> Asset | None:
    """The download for this computer; None where there is none."""
    return _ASSETS.get((sys.platform, _MACHINES.get(platform.machine().lower(), "")))


def _home(base: Path | None) -> Path:
    return base or data_dir() / "pandoc"


def _binary_name() -> str:
    return "pandoc.exe" if sys.platform == "win32" else "pandoc"


def installed(base: Path | None = None) -> Path | None:
    binary = _home(base) / VERSION / _binary_name()
    return binary if binary.is_file() else None


def remove(base: Path | None = None) -> None:
    shutil.rmtree(_home(base), ignore_errors=True)


def install(progress: Callable[[int, int], None], cancelled: Callable[[], bool], base: Path | None = None,
            client: httpx.Client | None = None) -> Path:
    """Download, verify and unpack pandoc. Nothing is left installed unless all of it succeeded."""
    wanted = asset()
    if wanted is None:
        raise PandocError("pandoc has no download for this computer.")
    home = _home(base)
    home.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home) as work:
        archive = Path(work) / wanted.name
        _download(_RELEASE + wanted.name, archive, wanted, progress, cancelled, client)
        binary = Path(work) / _binary_name()
        _unpack(archive, binary)
        binary.chmod(0o755)
        shutil.rmtree(home / VERSION, ignore_errors=True)
        (home / VERSION).mkdir()
        os.replace(binary, home / VERSION / binary.name)
    return installed(base)


def _download(url: str, path: Path, wanted: Asset, progress, cancelled, client) -> None:
    digest, done = hashlib.sha256(), 0
    own = client is None
    client = client or httpx.Client(timeout=30)
    try:
        with client.stream("GET", url, follow_redirects=True) as response, path.open("wb") as out:
            response.raise_for_status()
            for chunk in response.iter_bytes(1 << 16):
                if cancelled():
                    raise PandocError("Cancelled.")
                done += len(chunk)
                if done > wanted.size:
                    break  # not the file we know; the checksum below says so
                digest.update(chunk)
                out.write(chunk)
                progress(done, wanted.size)
    except httpx.HTTPError as e:
        raise PandocError(f"The download failed: {e}") from e
    finally:
        if own:
            client.close()
    if done != wanted.size or digest.hexdigest() != wanted.sha256:
        raise PandocError("The downloaded file is not the expected one, so it was not installed.")


def _unpack(archive: Path, binary: Path) -> None:
    """Only the program itself is taken out, under a name of our choosing."""
    wanted = binary.name
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                if name.rsplit("/", 1)[-1] == wanted:
                    with z.open(name) as source, binary.open("wb") as out:
                        shutil.copyfileobj(source, out)
                    return
    else:
        with tarfile.open(archive) as t:
            for member in t:
                if member.isfile() and member.name.rsplit("/", 1)[-1] == wanted:
                    with t.extractfile(member) as source, binary.open("wb") as out:
                        shutil.copyfileobj(source, out)
                    return
    raise PandocError("The archive does not hold pandoc.")


# --- converting ----------------------------------------------------------------
def definition() -> dict:
    """The OpenAI-style tool definition."""
    return {"type": "function", "function": {
        "name": CONVERT,
        "description": "Convert an existing file to another format (attached file or file in the folder). ALWAYS "
                       "use this to convert a file instead of rewriting its text. The user chooses where to save "
                       "the result.",
        "parameters": {"type": "object", "properties": {
            "source": {"type": "string", "description": "Name of the attached file, or path in the folder."},
            "filename": {"type": "string", "description": "Name of the result, ending in one of: "
                         + ", ".join(OUTPUTS) + "."}},
            "required": ["source", "filename"]},
    }}


def hint(path: str) -> str:
    """Added to what a model reads from a file, or small models retype the file to convert it."""
    return f'\n\n(To convert this file to another format, call {CONVERT} with source="{path}".)'


def arguments(raw: str | dict) -> dict:
    """A tool call's arguments (a JSON string or an object), cleaned."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    raw = raw if isinstance(raw, dict) else {}
    return {k: str(raw.get(k) or "").strip()[:500] for k in ("source", "filename")}


def result_name(filename: str) -> str:
    """A plain file name in a format that can be written."""
    suffix = Path(filename).suffix.lower()
    if suffix not in OUTPUTS:
        raise PandocError(f"Cannot write {suffix or 'a file without an extension'}. Possible: {', '.join(OUTPUTS)}.")
    return export.safe_name(filename, tuple(OUTPUTS))


def _literal(text: str) -> str:
    """Plain text as a pandoc document (its JSON form): nothing in it is read as markup, lines stay lines."""
    blocks = []
    for paragraph in text.split("\n\n"):
        inlines = []
        for number, line in enumerate(paragraph.strip("\n").split("\n")):
            if number:
                inlines.append({"t": "LineBreak"})
            if line:  # indentation as non-breaking spaces, which no writer collapses
                stripped = line.lstrip(" \t")
                indent = "\u00a0" * len(line[:len(line) - len(stripped)].expandtabs(4))
                inlines.append({"t": "Str", "c": indent + stripped})
        if inlines:
            blocks.append({"t": "Para", "c": inlines})
    return json.dumps({"pandoc-api-version": [1, 24], "meta": {}, "blocks": blocks})


def _prepare(source: Path, work: Path) -> tuple[Path, str, bool]:
    """(what to give pandoc, its input format, is only the text of the source in it)."""
    suffix = source.suffix.lower()
    try:
        if source.stat().st_size > formats.MAX_BYTES:
            raise PandocError("The file is too large.")
        if suffix in _BINARY_INPUTS:
            return source, _BINARY_INPUTS[suffix], False
        text, cut = formats.extract(source, formats.MAX_BYTES)  # also sorts out the encoding
    except formats.DocumentError as e:
        raise PandocError("The file cannot be read: it is damaged, protected or has no text.") from e
    except OSError as e:
        raise PandocError("The file cannot be opened.") from e
    if cut:
        raise PandocError("The file is too large.")
    given = work / "input"
    if suffix in _TEXT_INPUTS:
        given.write_text(text + "\n", encoding="utf-8")
        return given, _TEXT_INPUTS[suffix], False
    given.write_text(_literal(text), encoding="utf-8")
    return given, "json", suffix in _LAYOUT_LOST


def convert(binary: Path, source: Path, target: Path, cancelled: Callable[[], bool] = lambda: False) -> bool:
    """Write `source` to `target` in the format of its suffix. True if only the source's text could be taken."""
    output = OUTPUTS[target.suffix.lower()]
    with tempfile.TemporaryDirectory() as work:
        given, kind, text_only = _prepare(source, Path(work))
        # --sandbox: the document cannot make pandoc read other files or fetch anything.
        command = [str(binary), "+RTS", f"-M{_MEMORY}", "-RTS", "--sandbox", "--standalone",
                   "-f", kind, "-t", output, "-o", str(target.resolve())]
        if output == "html":
            command += ["--metadata", f"pagetitle={target.stem}"]
        _run([*command, "--", str(given.resolve())], work, cancelled)
    if not target.is_file():
        raise PandocError("pandoc wrote nothing.")
    return text_only


def _run(command: list[str], work: str, cancelled: Callable[[], bool]) -> None:
    hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Windows would flash a console
    try:
        process = subprocess.Popen(command, cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE, creationflags=hidden)
    except OSError as e:
        raise PandocError(f"pandoc could not be started: {e}") from e
    deadline = time.monotonic() + TIMEOUT
    while True:
        try:
            _, errors = process.communicate(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            if cancelled() or time.monotonic() > deadline:
                process.kill()
                process.communicate()
                raise PandocError("Cancelled." if cancelled() else "The conversion took too long.") from None
    if process.returncode:
        lines = errors.decode(errors="replace").strip().splitlines()
        raise PandocError(f"pandoc failed: {lines[-1][:200] if lines else process.returncode}")
