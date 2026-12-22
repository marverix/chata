"""Detect a model that has fallen into a repetition loop. Pure logic (no Qt, no OpenVINO).

Small models decoded greedily (Qwen3.5 without sampling settings, for one) can repeat the same
sentences forever, usually inside their reasoning, and never reach the answer. The server feeds every
streamed piece to a `LoopGuard` and stops generating when the tail of the text is one block repeated.
"""

WINDOW = 800  # characters of the tail that must be one block repeated
MAX_BLOCK = 200  # so at least four repeats fit in the window
MIN_DISTINCT = 3  # a block of one or two characters is a rule or padding ("-----"), not a loop
CHECK_EVERY = 24  # characters of new text between checks; the check itself is linear in WINDOW


def smallest_period(text: str) -> int:
    """Length of the shortest block whose repetition makes up `text` (len(text) if there is none)."""
    n = len(text)
    fail = [0] * n
    k = 0
    for i in range(1, n):
        while k and text[i] != text[k]:
            k = fail[k - 1]
        if text[i] == text[k]:
            k += 1
        fail[i] = k
    return n - fail[-1] if n else 0


def is_loop(tail: str) -> bool:
    """True if the end of `tail` is one block (up to MAX_BLOCK characters) repeated to fill WINDOW."""
    if len(tail) < WINDOW:
        return False
    window = tail[-WINDOW:]
    period = smallest_period(window)
    if period > MAX_BLOCK:
        return False
    # The block can start anywhere in the window, so judge the characters of one full cycle.
    block = window[-period:]
    return len({c for c in block if not c.isspace()}) >= MIN_DISTINCT


class LoopGuard:
    def __init__(self) -> None:
        self._tail = ""
        self._since_check = 0
        self.hit = False

    def feed(self, piece: str) -> bool:
        """Add streamed text; True once a loop is detected (and from then on)."""
        if self.hit:
            return True
        self._tail = (self._tail + piece)[-2 * WINDOW:]
        self._since_check += len(piece)
        if self._since_check >= CHECK_EVERY:
            self._since_check = 0
            self.hit = is_loop(self._tail)
        return self.hit
