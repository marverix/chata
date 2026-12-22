"""Turn the tool calls a model writes as text into OpenAI `tool_calls`.

Models emit calls in their own syntax; the formats handled here:
    <tool_call>{"name": "f", "arguments": {...}}</tool_call>           (Hermes / Qwen)
    <tool_call><function=f><parameter=k>v</parameter></function></tool_call>   (Qwen3-Coder)
    <|tool_call_start|>[f(a=1, b="x")]<|tool_call_end|>                (Liquid LFM)
    <function name="f"><param name="k">v</param></function>            (MiniCPM; values may be CDATA)
"""
import ast
import json
import re
import uuid

_BLOCK = re.compile(r"<tool_call>(.*?)(?:</tool_call>|\Z)", re.S)
_LFM = re.compile(r"<\|tool_call_start\|>(.*?)(?:<\|tool_call_end\|>|\Z)", re.S)
_FUNCTION = re.compile(r"<function=([^>\s]+)>(.*?)(?:</function>|\Z)", re.S)
_PARAMETER = re.compile(r"<parameter=([^>\s]+)>\n?(.*?)\n?</parameter>", re.S)
MARKERS = ("<tool_call", "<|tool_call_start|>", "<function name=")
_MINICPM = re.compile(r'<function name="([^"]+)">(.*?)(?:</function>|\Z)', re.S)
_MINICPM_PARAM = re.compile(r'<param name="([^"]+)">(.*?)</param>', re.S)
_CDATA = re.compile(r"\A\s*<!\[CDATA\[(.*?)\]\]>\s*\Z", re.S)
_THINK = re.compile(r"<think>.*?</think>", re.S)
_THINK_OPENED_BY_TEMPLATE = re.compile(r"\A.*?</think>", re.S)  # the chat template already wrote <think>


def _call(name: str, arguments: dict) -> dict:
    return {
        "id": "call_" + uuid.uuid4().hex[:16],
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)},
    }


def _value(text: str):
    """Parameter values are plain text; JSON-looking ones become structured."""
    try:
        return json.loads(text)
    except ValueError:
        return text


def _from_block(body: str) -> list[dict]:
    body = body.strip()
    if body.startswith(("{", "[")):
        try:
            data = json.loads(body)
        except ValueError:
            return []
        items = data if isinstance(data, list) else [data]
        calls = []
        for item in items:
            if isinstance(item, dict) and "name" in item:
                args = item.get("arguments", item.get("parameters", {}))
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                calls.append(_call(item["name"], args if isinstance(args, dict) else {}))
        return calls
    return [
        _call(name, {k: _value(v) for k, v in _PARAMETER.findall(inner)})
        for name, inner in _FUNCTION.findall(body)
    ]


def _from_minicpm(text: str) -> list[dict]:
    calls = []
    for name, inner in _MINICPM.findall(text):
        args = {}
        for key, raw in _MINICPM_PARAM.findall(inner):
            cdata = _CDATA.match(raw)
            args[key] = cdata.group(1) if cdata else _value(raw)
        calls.append(_call(name, args))
    return calls


def _literal(node: ast.expr):
    try:
        return ast.literal_eval(node)
    except ValueError:
        return ast.unparse(node)


def _from_pythonic(body: str) -> list[dict]:
    try:
        tree = ast.parse(body.strip(), mode="eval").body
    except SyntaxError:
        return []
    nodes = tree.elts if isinstance(tree, ast.List) else [tree]
    calls = []
    for node in nodes:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            calls.append(_call(node.func.id, {kw.arg: _literal(kw.value) for kw in node.keywords if kw.arg}))
    return calls


def parse(text: str) -> tuple[str, list[dict]]:
    """Return (text without the calls, tool_calls)."""
    original = text
    if "<think>" not in text:
        text = _THINK_OPENED_BY_TEMPLATE.sub("", text)
    calls: list[dict] = []
    for block in _BLOCK.findall(_THINK.sub("", text)):
        calls += _from_block(block)
    for block in _LFM.findall(text):
        calls += _from_pythonic(block)
    calls += _from_minicpm(_THINK.sub("", text))
    if not calls:
        # a reply that is only reasoning is better than an empty message
        return text.strip() or original.replace("</think>", "").strip(), []
    rest = _MINICPM.sub("", _LFM.sub("", _BLOCK.sub("", text)))
    return rest.strip(), calls


def assistant_message(m: dict) -> dict:
    """Prepare an OpenAI assistant `tool_calls` message for the chat template (arguments as objects)."""
    out = []
    for c in m.get("tool_calls") or []:
        fn = c.get("function", {})
        args = fn.get("arguments", {})
        if isinstance(args, str):
            try:
                args = json.loads(args or "{}")
            except ValueError:
                args = {}
        out.append({"id": c.get("id", ""), "type": "function", "function": {"name": fn.get("name", ""), "arguments": args}})
    return {"role": "assistant", "content": m.get("content") or "", "tool_calls": out}


def partial_marker_len(text: str) -> int:
    """Length of the longest tail of `text` that could still grow into a call marker."""
    for n in range(min(len(text), max(map(len, MARKERS)) - 1), 0, -1):
        if any(m.startswith(text[-n:]) for m in MARKERS):
            return n
    return 0
