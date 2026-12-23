"""Keep the markup some models write as special tokens.

Decoding normally drops special tokens. Gemma 4, gpt-oss, Qwen4 and MiniCPM5 write their tool calls (and some
their reasoning) with such tokens, so a call would arrive as bare text nobody can recognise. For those models
the server decodes with special tokens kept and filters the stream here: markup stays, the rest is dropped, and
reasoning marked in the model's own way becomes `<think>`.
"""
import json
from pathlib import Path

# A model with any of these as a special token needs the raw text.
MARKUP = frozenset({
    "<tool_call>", "</tool_call>", "<think>", "</think>",
    "<function", "</function>", "<param", "</param>",  # MiniCPM5
    "<|tool_call|>", "<|python_tag|>", "[TOOL_CALLS]",
    "<|tool_call>", "<tool_call|>", '<|"|>', "<|channel>", "<channel|>",  # Gemma 4
    "<|channel|>", "<|message|>", "<|constrain|>", "<|call|>",  # gpt-oss ("harmony")
})
# Harmony's turn markers: other models use the same names to end a reply, so they count only with it.
HARMONY = frozenset({"<|start|>", "<|end|>"})
_GEMMA_OPEN, _GEMMA_CLOSE = "<|channel>", "<channel|>"


def special_tokens(model_dir: str | Path) -> frozenset[str]:
    try:
        data = json.loads((Path(model_dir) / "tokenizer.json").read_text(encoding="utf-8"))
        return frozenset(t["content"] for t in data.get("added_tokens", []) if t.get("special"))
    except (OSError, ValueError, KeyError, TypeError):
        return frozenset()


class Filter:
    """Stream filter for one reply. `feed` returns what can be shown so far, `flush` the rest."""

    def __init__(self, specials: frozenset[str]):
        keep = MARKUP | HARMONY if "<|channel|>" in specials else MARKUP
        self._drop = sorted(specials - keep, key=len, reverse=True)
        self._all = specials
        self._harmony = "<|channel|>" in specials
        self._pending = ""
        self._thinking = False

    def feed(self, text: str) -> str:
        self._pending += text
        hold = self._partial()
        ready, self._pending = self._pending[:len(self._pending) - hold], self._pending[len(self._pending) - hold:]
        return self._convert(ready)

    def flush(self) -> str:
        ready, self._pending = self._pending, ""
        return self._convert(ready, final=True)

    def _partial(self) -> int:
        """Length of the tail that is not complete yet: part of a special token, or a header being written."""
        text = self._pending
        hold = 0
        # "<|channel>thought\n", "<|channel|>analysis<|message|>" and "<|start|>assistant" are read as a whole
        for opener, end in ((_GEMMA_OPEN, "\n"), ("<|channel|>", "<|message|>"), ("<|start|>", "<|channel|>")):
            at = text.rfind(opener)
            if opener in self._all and at >= 0 and end not in text[at + len(opener):] and len(text) - at < 120:
                hold = max(hold, len(text) - at)
        longest = max(map(len, self._all), default=0)
        for n in range(min(len(text), longest - 1), hold, -1):
            if any(len(t) > n and t.startswith(text[-n:]) for t in self._all):
                return n
        return hold

    def _convert(self, text: str, final: bool = False) -> str:
        if self._harmony:
            text = self._convert_harmony(text)
        else:
            text = self._convert_gemma(text)
        for token in self._drop:
            text = text.replace(token, "")
        if final and self._thinking:
            text, self._thinking = text + "</think>", False
        return text

    def _convert_gemma(self, text: str) -> str:
        out = ""
        while _GEMMA_OPEN in text or _GEMMA_CLOSE in text:
            opens, closes = text.find(_GEMMA_OPEN), text.find(_GEMMA_CLOSE)
            if opens >= 0 and (closes < 0 or opens < closes):
                before = text[:opens]
                _channel, _, text = text[opens + len(_GEMMA_OPEN):].partition("\n")  # the channel's name
                out, self._thinking = out + before + "<think>", True
            else:
                out, text = out + text[:closes] + "</think>", text[closes + len(_GEMMA_CLOSE):]
                self._thinking = False
        return out + text

    def _convert_harmony(self, text: str) -> str:
        """Analysis channel -> reasoning, final -> answer; a commentary (tool call) header is left for the parser."""
        out = ""
        while "<|channel|>" in text:
            before, _, rest = text.partition("<|channel|>")
            header, found, after = rest.partition("<|message|>")
            out += before
            channel = header.split()[0] if header.split() else ""
            if channel.startswith("analysis") and "to=" not in header:
                out += "" if self._thinking else "<think>"
                self._thinking = True
                text = after
                continue
            if self._thinking:
                out, self._thinking = out + "</think>", False
            if channel.startswith("final") or not found:
                text = after
            elif "to=" not in header and "to=" not in before:
                text = after  # commentary meant for the user
            else:
                out += "<|channel|>" + header + "<|message|>"
                text = after
        return (out + text).replace("<|start|>assistant", "").replace("<|end|>", "")
