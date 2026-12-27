"""Turn the tool calls a model writes as text into OpenAI `tool_calls`.

Every family has its own syntax; each is one `_Format` below (a marker to watch for while streaming, and a
pattern that reads the calls). Formats handled:
    <tool_call>{"name": "f", "arguments": {...}}</tool_call>           (Hermes, Qwen 2.5 / 3)
    <tool_call><function=f><parameter=k>v</parameter></function></tool_call>   (Qwen 3.5+, Coder, LFM3)
    <|tool_call_start|>[f(a=1, b="x")]<|tool_call_end|>                (Liquid LFM 2.x)
    <function name="f"><param name="k">v</param></function>            (MiniCPM; values may be CDATA)
    <|tool_call>call:f{a:<|"|>x<|"|>,n:1}<tool_call|>                   (Gemma 4)
    <|channel|>commentary to=functions.f <|constrain|>json<|message|>{...}<|call|>   (gpt-oss)
    <|tool_call|>[{...}]<|/tool_call|>  or  functools[{...}]            (Phi-4-mini)
    [TOOL_CALLS][{...}]  or  [TOOL_CALLS]f[ARGS]{...}                   (Mistral)
    <atem:invoke name="f"><atem:parameter name="k">v</atem:parameter></atem:invoke>   (Muse)
    <|python_tag|>{...}  or a bare {"name": ..., "parameters": {...}}    (Llama 3)
Some of these are special tokens; `llm/special.py` keeps them in the decoded text.
"""
import ast
import json
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass

_FUNCTION = re.compile(r"<function=([^>\s]+)>(.*?)(?:</function>|\Z)", re.S)
_PARAMETER = re.compile(r"<parameter=([^>\s]+)>\n?(.*?)\n?</parameter>", re.S)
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


def _from_items(data) -> list[dict]:
    """`{"name": ..., "arguments" | "parameters": {...}}`, one or a list."""
    calls = []
    for item in data if isinstance(data, list) else [data]:
        if isinstance(item, dict) and isinstance(item.get("function"), dict):
            item = item["function"]
        if isinstance(item, dict) and "name" in item:
            args = item.get("arguments", item.get("parameters", {}))
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            calls.append(_call(item["name"], args if isinstance(args, dict) else {}))
    return calls


def _json_at(text: str):
    """The JSON value `text` starts with (whatever follows it), or None."""
    try:
        return json.JSONDecoder().raw_decode(text.lstrip())[0]
    except ValueError:
        return None


def _from_xml(body: str) -> list[dict]:
    return [
        _call(name, {k: _value(v) for k, v in _PARAMETER.findall(inner)})
        for name, inner in _FUNCTION.findall(body)
    ]


def _from_block(body: str) -> list[dict]:
    body = body.strip()
    return _from_items(_json_at(body)) if body.startswith(("{", "[")) else _from_xml(body)


def _from_minicpm(match: re.Match) -> list[dict]:
    args = {}
    for key, raw in _MINICPM_PARAM.findall(match.group(2)):
        cdata = _CDATA.match(raw)
        args[key] = cdata.group(1) if cdata else _value(raw)
    return [_call(match.group(1), args)]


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


class _Gemma:
    """Gemma 4's argument notation: `{key:value,...}`, strings between `<|"|>`, nested objects and lists."""

    QUOTE = '<|"|>'

    def __init__(self, text: str):
        self.text, self.at = text, 0

    def value(self):
        self._space()
        if self._take(self.QUOTE):
            end = self.text.find(self.QUOTE, self.at)
            end = len(self.text) if end < 0 else end
            out, self.at = self.text[self.at:end], end + len(self.QUOTE)
            return out
        if self._take("{"):
            out = {}
            while not self._take("}") and self.at < len(self.text):
                key = self._until(":").strip().strip('"')
                out[key.replace(self.QUOTE, "")] = self.value()
                self._take(",")
            return out
        if self._take("["):
            out = []
            while not self._take("]") and self.at < len(self.text):
                out.append(self.value())
                self._take(",")
            return out
        return _value(self._until(",}]", consume=False).strip())

    def _space(self) -> None:
        while self.at < len(self.text) and self.text[self.at].isspace():
            self.at += 1

    def _take(self, token: str) -> bool:
        self._space()
        if self.text.startswith(token, self.at):
            self.at += len(token)
            return True
        return False

    def _until(self, stops: str, consume: bool = True) -> str:
        start = self.at
        while self.at < len(self.text) and self.text[self.at] not in stops:
            self.at += 1
        out = self.text[start:self.at]
        self.at += consume
        return out


def _from_gemma(match: re.Match) -> list[dict]:
    args = _Gemma(match.group(2)).value()
    return [_call(match.group(1), args if isinstance(args, dict) else {})]


def _from_mistral(body: str) -> list[dict]:
    body = body.strip()
    if body.startswith(("[", "{")):
        return _from_items(_json_at(body))
    calls = []
    for name, rest in re.findall(r"([\w.-]+)\s*(?:\[ARGS\])?\s*(?=\{)((?:(?!\[TOOL_CALLS\]).)*)", body, re.S):
        calls += _from_items({"name": name, "arguments": _json_at(rest) or {}})
    return calls


@dataclass(frozen=True)
class _Format:
    marker: str  # text that announces a call: streaming stops here until the call is complete
    pattern: re.Pattern  # one match per call (or per block of calls), including its wrapping
    read: Callable[[re.Match], list[dict]]


def _format(marker: str, pattern: str, read) -> _Format:
    return _Format(marker, re.compile(pattern, re.S), read)


# Order matters: a wrapped call is read (and removed) before the bare form inside it could match again.
FORMATS = (
    _format("<tool_call", r"<tool_call>(.*?)(?:</tool_call>|\Z)", lambda m: _from_block(m.group(1))),
    _format("<|tool_call_start|>", r"<\|tool_call_start\|>(.*?)(?:<\|tool_call_end\|>|\Z)",
            lambda m: _from_pythonic(m.group(1))),
    _format("<|tool_call>", r"<\|tool_call>\s*call:([\w.-]+)(\{.*?)(?:<tool_call\|>|\Z)", _from_gemma),
    _format("<|tool_call|>", r"<\|tool_call\|>(.*?)(?:<\|/tool_call\|>|\Z)",
            lambda m: _from_items(_json_at(m.group(1)))),
    _format("functools[", r"functools(\[.*\])", lambda m: _from_items(_json_at(m.group(1)))),
    _format("[TOOL_CALLS]", r"\[TOOL_CALLS\](.*)\Z", lambda m: _from_mistral(m.group(1))),
    _format("<|python_tag|>", r"<\|python_tag\|>(.*)\Z", lambda m: _from_items(_json_at(m.group(1)))),
    _format("<|channel|>commentary",
            r"(?:<\|start\|>assistant)?(?: to=functions\.[\w.-]+)?<\|channel\|>[^<]*?(?:<\|constrain\|>[^<]*)?<\|message\|>"
            r"(.*?)(?:<\|call\|>|\Z)", lambda m: _from_harmony(m)),
    _format("<atem:function_calls>", r"<atem:function_calls>(.*?)(?:</atem:function_calls>|\Z)",
            lambda m: _from_atem(m.group(1))),
    _format("<function name=", r'<function name="([^"]+)">(.*?)(?:</function>|\Z)', lambda m: _from_minicpm(m)),
    _format("<function=", r"<function=[^>\s]+>.*?(?:</function>|\Z)", lambda m: _from_xml(m.group(0))),
)
MARKERS = tuple(f.marker for f in FORMATS)


def _from_harmony(match: re.Match) -> list[dict]:
    name = re.search(r"to=functions\.([\w.-]+)", match.group(0))
    args = _json_at(match.group(1))
    return [_call(name.group(1), args if isinstance(args, dict) else {})] if name else []


def _from_atem(body: str) -> list[dict]:
    return [
        _call(name, {k: _value(v.strip("\n")) for k, v in
                     re.findall(r'<atem:parameter name="([^"]+)">(.*?)</atem:parameter>', inner, re.S)})
        for name, inner in re.findall(r'<atem:invoke name="([^"]+)">(.*?)(?:</atem:invoke>|\Z)', body, re.S)
    ]


def _from_bare_json(text: str, tool_names) -> list[dict]:
    """Llama 3 writes just the JSON, and Granite often the closing `</tool_call>` without the opening tag.
    Only a whole reply naming an offered tool counts."""
    try:
        data = json.loads(text.strip().removesuffix("</tool_call>"))
    except ValueError:
        return []
    calls = _from_items(data)
    return calls if calls and all(c["function"]["name"] in tool_names for c in calls) else []


def parse(text: str, tool_names=()) -> tuple[str, list[dict]]:
    """Return (text without the calls, tool_calls). `tool_names` are the tools that were offered."""
    original = text
    if "<think>" not in text:
        text = _THINK_OPENED_BY_TEMPLATE.sub("", text)
    calls: list[dict] = []
    rest = _THINK.sub("", text)
    for fmt in FORMATS:
        found = []

        def take(match: re.Match, fmt=fmt, found=found) -> str:
            read = fmt.read(match)
            found.extend(read)
            return "" if read else match.group(0)

        rest = fmt.pattern.sub(take, rest)
        calls += found
    if not calls:
        calls = _from_bare_json(rest, tool_names)
        if calls:
            return "", calls
        # a reply that is only reasoning is better than an empty message
        return text.strip() or original.replace("</think>", "").strip(), []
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
