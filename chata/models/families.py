"""Which model family a repository belongs to, so the UI can show its logo.

The family is the start of the model name without the organisation: `OpenVINO/Qwen3.5-4B-int4-ov` is
`qwen3.5-4b-int4-ov`, which starts with `qwen`. The known families are the PNG files in `assets/models/`
(`qwen.png`, `llama.png`, ...); to add one, drop a file there. Names that differ from the file name
(Mixtral is a Mistral model) go in `ALIASES`. Pure logic, no Qt.
"""
from functools import cache
from pathlib import Path

ICON_DIR = Path(__file__).resolve().parent.parent / "assets" / "models"
ALIASES = {
    "mixtral": "mistral", "pixtral": "mistral", "ministral": "mistral", "codestral": "mistral",
    "codellama": "llama", "qwq": "qwen", "codeqwen": "qwen",
    "gpt-j": "eleutherai", "gpt-neox": "eleutherai", "pythia": "eleutherai",
}


@cache
def _known() -> dict[str, str]:
    """prefix -> icon file stem."""
    known = {p.stem: p.stem for p in ICON_DIR.glob("*.png")}
    known.update({alias: target for alias, target in ALIASES.items() if target in known})
    return known


def family(repo_id: str) -> str | None:
    """The icon name for a repository, or None when we have no logo for its family."""
    name = repo_id.split("/")[-1].lower()
    best = None
    for prefix, stem in _known().items():
        # The prefix must end the word: `phi-4` is Phi, `phind-...` is not.
        if name.startswith(prefix) and (len(name) == len(prefix) or not name[len(prefix)].isalpha()):
            if best is None or len(prefix) > len(best[0]):
                best = (prefix, stem)
    return best[1] if best else None


def icon_path(repo_id: str) -> Path | None:
    stem = family(repo_id)
    return ICON_DIR / f"{stem}.png" if stem else None
