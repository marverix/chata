"""Separate a model's reasoning from its answer.

Models wrap their reasoning in <think>…</think>. Some chat templates already write the opening tag
into the prompt, so the output then contains only the closing tag; `Splitter(thinking=True)` covers
that. Pure logic (no Qt, no OpenVINO) so the server and the chat window share it.
"""
OPEN, CLOSE = "<think>", "</think>"
REASONING, CONTENT = "reasoning", "content"


class Splitter:
    """Incremental: feed it tokens, get back (kind, text) pieces with the tags removed."""

    def __init__(self, thinking: bool = False):
        self.thinking = thinking
        self._buf = ""
        self._trim = thinking  # drop the blank lines a template puts after the tag

    def start(self, thinking: bool) -> None:
        """Set the state at the start of a reply (the template may have opened <think> already)."""
        self.thinking = self._trim = thinking

    def feed(self, text: str) -> list[tuple[str, str]]:
        self._buf += text
        out: list[tuple[str, str]] = []
        while True:
            marker = CLOSE if self.thinking else OPEN
            at = self._buf.find(marker)
            if at >= 0:
                self._emit(out, self._buf[:at])
                self._buf = self._buf[at + len(marker):]
                self.thinking = not self.thinking
                self._trim = True
                continue
            keep = _partial(self._buf, marker)
            self._emit(out, self._buf[:len(self._buf) - keep])
            self._buf = self._buf[len(self._buf) - keep:]
            return out

    def flush(self) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        self._emit(out, self._buf)
        self._buf = ""
        return out

    def _emit(self, out: list[tuple[str, str]], text: str) -> None:
        if self._trim:
            text = text.lstrip()
        if text:
            self._trim = False
            out.append((REASONING if self.thinking else CONTENT, text))


def _partial(text: str, marker: str) -> int:
    """Length of the tail of `text` that could still become `marker`."""
    for n in range(min(len(text), len(marker) - 1), 0, -1):
        if marker.startswith(text[-n:]):
            return n
    return 0


def split(text: str, thinking: bool = False) -> tuple[str, str]:
    """(reasoning, answer) of a complete reply."""
    s = Splitter(thinking)
    pieces = s.feed(text) + s.flush()
    return ("".join(t for k, t in pieces if k == REASONING).strip(),
            "".join(t for k, t in pieces if k == CONTENT).strip())


def compose(reasoning: str, answer: str) -> str:
    """The stored form of a reply: explicit tags, so it can be split again without any context."""
    return f"{OPEN}{reasoning}{CLOSE}{answer}" if reasoning else answer


def split_stored(text: str) -> tuple[str, str]:
    """Split a stored reply. A bare closing tag (older messages) means everything before it was reasoning."""
    if CLOSE in text and OPEN not in text.split(CLOSE, 1)[0]:
        return split(text, thinking=True)
    return split(text)
