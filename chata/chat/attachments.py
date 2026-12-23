"""Images attached to chat messages. Pure logic (Pillow), no Qt.

A message keeps the *paths* of its images. By default the file is copied into the app's data folder, so
the history keeps working when the original is moved or deleted; the user can instead keep only the path
(then the image is gone from the history once the original is). What the model gets is prepared at send
time: shrunk to `MAX_SIDE` unless the user asked for the original size.
"""
import base64
import hashlib
import io
import shutil
import uuid
from pathlib import Path

from PIL import Image, ImageOps

from chata.core import paths

EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
MAX_IMAGES = 4  # per message
MAX_SIDE = 1024  # longer side after shrinking: a big image is thousands of tokens to prefill
THUMB_SIDE = 320
_MIME = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}


def is_image(path: str | Path) -> bool:
    return Path(path).suffix.lower() in EXTENSIONS


def folder() -> Path:
    target = paths.data_dir() / "attachments"
    target.mkdir(exist_ok=True)
    return target


def store(source: str | Path, copy: bool) -> str:
    """The path to remember for an attached file: our own copy, or the original when `copy` is off."""
    source = Path(source).resolve()
    if not copy or source.parent == folder().resolve():  # pasted pictures already live in our folder
        return str(source)
    target = folder() / f"{uuid.uuid4().hex}{source.suffix.lower()}"
    shutil.copyfile(source, target)
    return str(target)


def forget(stored: list[str]) -> None:
    """Delete our copies (never an original the user pointed us to)."""
    own = folder().resolve()
    for name in stored:
        path = Path(name)
        if path.resolve().parent == own:
            path.unlink(missing_ok=True)


def encode(path: str | Path, downscale: bool) -> str:
    """A `data:` URI with the image, as the OpenAI API wants it."""
    with Image.open(path) as img:
        fmt = img.format or "PNG"
        shrink = downscale and max(img.size) > MAX_SIDE
        if not shrink:
            return f"data:{_MIME.get(fmt, 'image/png')};base64,{base64.b64encode(Path(path).read_bytes()).decode()}"
        img = ImageOps.exif_transpose(img)
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        if "A" in img.getbands():
            img.save(out, "PNG")
            mime = "image/png"
        else:
            img.convert("RGB").save(out, "JPEG", quality=90)
            mime = "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(out.getvalue()).decode()}"


def thumbnail(path: str | Path) -> Path | None:
    """A small cached copy for the transcript; None when the file is gone or not readable."""
    source = Path(path)
    try:
        key = hashlib.sha1(f"{source}:{source.stat().st_mtime_ns}".encode()).hexdigest()[:20]
        target = paths.thumbnails_dir() / f"{key}.png"
        if not target.is_file():
            with Image.open(source) as img:
                img = ImageOps.exif_transpose(img)
                img.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.Resampling.LANCZOS)
                img.save(target, "PNG")
        return target
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
