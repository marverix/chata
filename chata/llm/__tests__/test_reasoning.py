from chata.llm import reasoning
from chata.llm.reasoning import CONTENT, REASONING, Splitter


def run(tokens, thinking=False):
    s = Splitter(thinking)
    pieces = [p for t in tokens for p in s.feed(t)] + s.flush()
    merged = []
    for kind, text in pieces:
        if merged and merged[-1][0] == kind:
            merged[-1] = (kind, merged[-1][1] + text)
        else:
            merged.append((kind, text))
    return merged


def test_template_opened_thinking_has_only_a_closing_tag():
    assert run(["Let me ", "think.", "</think>", "\n\nAnswer"], thinking=True) == [
        (REASONING, "Let me think."), (CONTENT, "Answer")]


def test_explicit_tags_split_across_tokens():
    assert run(["<thi", "nk>why</th", "ink>ok"]) == [(REASONING, "why"), (CONTENT, "ok")]


def test_plain_answer_and_lookalike_text_pass_through():
    assert run(["a < b ", "and <b>bold</b>"]) == [(CONTENT, "a < b and <b>bold</b>")]


def test_unfinished_tag_is_flushed_at_the_end():
    assert run(["text <thi"]) == [(CONTENT, "text <thi")]


def test_split_complete_reply():
    assert reasoning.split("<think>plan</think>\nAnswer") == ("plan", "Answer")
    assert reasoning.split("plan</think>Answer", thinking=True) == ("plan", "Answer")
    assert reasoning.split("no thinking") == ("", "no thinking")


def test_stored_form_roundtrip_and_legacy_messages():
    stored = reasoning.compose("plan", "Answer")
    assert reasoning.split_stored(stored) == ("plan", "Answer")
    assert reasoning.split_stored("old reasoning</think>\n\nOld answer") == ("old reasoning", "Old answer")
    assert reasoning.split_stored("plain") == ("", "plain")
