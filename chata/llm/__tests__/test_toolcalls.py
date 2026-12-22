import json

from chata.llm import toolcalls


def args(call):
    return json.loads(call["function"]["arguments"])


def test_qwen_coder_xml():
    text = "Checking.<tool_call>\n<function=search>\n<parameter=query>\n/tmp/test/golang-project\n</parameter>\n</function>\n</tool_call>"
    rest, calls = toolcalls.parse(text)
    assert rest == "Checking."
    assert calls[0]["function"]["name"] == "search"
    assert args(calls[0]) == {"query": "/tmp/test/golang-project"}


def test_xml_parameter_types_and_unclosed_block():
    rest, calls = toolcalls.parse("<tool_call><function=f><parameter=n>3</parameter><parameter=s>abc</parameter></function>")
    assert args(calls[0]) == {"n": 3, "s": "abc"}


def test_hermes_json():
    rest, calls = toolcalls.parse('<tool_call>{"name": "read", "arguments": {"path": "a.go"}}</tool_call>')
    assert rest == ""
    assert calls[0]["function"]["name"] == "read" and args(calls[0]) == {"path": "a.go"}


def test_lfm_pythonic_with_several_calls():
    rest, calls = toolcalls.parse('<|tool_call_start|>[read(path="a.go", limit=5), ls(dir="/x")]<|tool_call_end|>')
    assert [c["function"]["name"] for c in calls] == ["read", "ls"]
    assert args(calls[0]) == {"path": "a.go", "limit": 5}


def test_plain_text_and_reasoning_are_untouched():
    assert toolcalls.parse("just text") == ("just text", [])
    assert toolcalls.parse("I should look.</think>Done.") == ("Done.", [])
    text = "<think>use <tool_call>{}</tool_call></think>answer"
    assert toolcalls.parse(text) == (text, [])


def test_history_arguments_become_objects():
    m = {"role": "assistant", "content": None,
         "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "f", "arguments": '{"a": 1}'}}]}
    out = toolcalls.assistant_message(m)
    assert out["tool_calls"][0]["function"]["arguments"] == {"a": 1}
    assert out["content"] == ""


def test_partial_marker_is_held_back_while_streaming():
    assert toolcalls.partial_marker_len("hello <tool_c") == len("<tool_c")
    assert toolcalls.partial_marker_len("a < b") == 0
    assert toolcalls.partial_marker_len("x <|tool_call_sta") == len("<|tool_call_sta")


def test_minicpm_function_with_params_and_cdata():
    text = ('Plan done.</think>I will write it.<function name="write">'
            '<param name="path">tree.py</param>'
            '<param name="content"><![CDATA[print("a < b")\nprint(1)]]></param>'
            '<param name="count">3</param></function>')
    rest, calls = toolcalls.parse(text)
    assert rest == "I will write it."
    assert calls[0]["function"]["name"] == "write"
    assert args(calls[0]) == {"path": "tree.py", "content": 'print("a < b")\nprint(1)', "count": 3}


def test_minicpm_marker_is_held_back_while_streaming():
    assert toolcalls.partial_marker_len('text <function na') == len("<function na")
