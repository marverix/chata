import json

from chata.llm import reasoning, special, toolcalls

GEMMA = frozenset({"<|tool_call>", "<tool_call|>", '<|"|>', "<|channel>", "<channel|>", "<|turn>", "<turn|>", "<eos>"})
HARMONY = frozenset({"<|channel|>", "<|message|>", "<|constrain|>", "<|call|>", "<|start|>", "<|end|>", "<|return|>"})


def stream(specials, pieces):
    f = special.Filter(specials)
    return "".join(f.feed(p) for p in pieces) + f.flush()


def test_gemma_call_keeps_markup_and_drops_turn_tokens():
    text = stream(GEMMA, ["<|tool_call>", "call:search_web{query:", '<|"|>', "a, {b}", '<|"|>', "}", "<tool_call|>",
                          "<turn|>", "<eos>"])
    rest, calls = toolcalls.parse(text)
    assert rest == ""
    assert calls[0]["function"]["name"] == "search_web"
    assert json.loads(calls[0]["function"]["arguments"]) == {"query": "a, {b}"}


def test_gemma_thought_channel_becomes_reasoning_even_in_small_pieces():
    raw = "<|channel>thought\nHmm.<channel|>Paris<turn|>"
    text = stream(GEMMA, list(raw))
    assert text == "<think>Hmm.</think>Paris"
    assert reasoning.split(text) == ("Hmm.", "Paris")


def test_harmony_channels_and_call():
    text = stream(HARMONY, ["<|channel|>", "analysis", "<|message|>", "Look it up.", "<|end|>",
                            "<|start|>", "assistant", "<|channel|>", "commentary to=functions.search_web ",
                            "<|constrain|>", "json", "<|message|>", '{"query": "x"}', "<|call|>"])
    assert text.startswith("<think>Look it up.</think>")
    rest, calls = toolcalls.parse(reasoning.split(text)[1])
    assert rest == "" and calls[0]["function"]["name"] == "search_web"
    assert json.loads(calls[0]["function"]["arguments"]) == {"query": "x"}


def test_harmony_final_answer():
    text = stream(HARMONY, ["<|channel|>analysis<|message|>Easy.<|end|><|start|>assistant",
                            "<|channel|>final<|message|>Paris<|return|>"])
    assert text == "<think>Easy.</think>Paris"


def test_special_tokens_are_read_from_the_tokenizer(tmp_path):
    (tmp_path / "tokenizer.json").write_text(json.dumps({"added_tokens": [
        {"content": "<|tool_call>", "special": True}, {"content": "<think>", "special": False}]}))
    assert special.special_tokens(tmp_path) == {"<|tool_call>"}
    assert special.special_tokens(tmp_path / "missing") == frozenset()
