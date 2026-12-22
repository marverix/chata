from chata.llm import loops
from chata.llm.loops import LoopGuard


def stream(guard: LoopGuard, text: str, piece: int = 3) -> int | None:
    """Feed `text` in small pieces like tokens; the offset where the guard fired, or None."""
    for i in range(0, len(text), piece):
        if guard.feed(text[i:i + piece]):
            return i
    return None


NATURAL = (
    "Let me think about the synonyms of the verb. To usurp means to seize power or a position that is "
    "not rightfully yours. Related words: appropriate, seize, commandeer, take over, arrogate. "
    "Each differs in tone: arrogate stresses claiming a right one does not have, while commandeer is "
    "about taking something for one's own use, often by force or authority. "
) * 1  # a long natural paragraph, nothing repeats four times


def test_a_repeated_sentence_is_a_loop():
    text = NATURAL + "Wait, let me double check the definition of the word once more. " * 30
    assert stream(LoopGuard(), text) is not None


def test_detected_soon_after_the_loop_starts():
    loop = "Hmm, maybe I should reconsider the whole approach from the beginning. "
    text = NATURAL + loop * 40
    fired = stream(LoopGuard(), text)
    assert fired is not None and fired < len(NATURAL) + len(loop) * 16


def test_loop_with_a_changing_start_is_found_wherever_the_cycle_begins():
    text = "x" * 7 + "abcdefghij klmnop. " * 60
    assert stream(LoopGuard(), text) is not None


def test_ordinary_text_is_not_a_loop():
    text = " ".join(f"Sentence number {i} says something different about topic {i * 7 % 13}." for i in range(60))
    assert stream(LoopGuard(), text) is None


def test_short_repeats_are_not_enough():
    assert stream(LoopGuard(), NATURAL + "Okay. " * 5 + NATURAL) is None


def test_rules_and_padding_are_not_loops():
    assert stream(LoopGuard(), "-" * 2000) is None
    assert stream(LoopGuard(), "= " * 1000) is None
    assert stream(LoopGuard(), "\n" * 1500) is None


def test_a_numbered_list_is_not_a_loop():
    text = "\n".join(f"{i}. item {i}" for i in range(1, 200))
    assert stream(LoopGuard(), text) is None


def test_stays_hit_once_hit():
    g = LoopGuard()
    assert stream(g, "Same thing again and again. " * 80) is not None
    assert g.feed("something new") is True and g.hit


def test_smallest_period():
    assert loops.smallest_period("abcabcabc") == 3
    assert loops.smallest_period("abcabcab") == 3
    assert loops.smallest_period("abcd") == 4
    assert loops.smallest_period("") == 0
