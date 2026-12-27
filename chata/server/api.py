"""OpenAI-compatible server around an OpenVINO GenAI pipeline.

Run by the app as a separate process:
    python -m chata.server --model-dir DIR --model-id ID --device GPU --port 8000
Requests are handled one at a time (pipeline lock).
"""
import argparse
import asyncio
import json
import re
import sys
import threading
import time
import uuid
from pathlib import Path

import openvino_genai as ov
import uvicorn
from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict

from chata.models import layout
from chata.llm import loops, reasoning, special, toolcalls
from chata.core import paths

KEEPALIVE_S = 10
QUIET = (reasoning.CONTENT, "")  # queue item meaning "nothing arrived"
FINISH = "finish"  # queue item ("finish", "length" | "repetition") when the reply ended early
REPETITION = "repetition"
PREFILL_CHUNK = 512  # tokens per forward pass while reading the prompt
KV_CACHE_GB = 2
MAX_NEW_TOKENS = 8192
DEVICE_ERRORS = ("[GPU]", "CL_", "clFinish", "clWaitForEvents")


def log(msg: str) -> None:
    print(f"[chata.server] {time.strftime('%H:%M:%S')} {msg}", file=sys.stderr, flush=True)


class ChatReq(BaseModel):
    model_config = ConfigDict(extra="allow")
    messages: list[dict]
    stream: bool = False
    max_tokens: int | None = None
    temperature: float | None = None  # unset: use the model's own recommended sampling
    top_p: float | None = None
    tools: list[dict] | None = None
    tool_choice: str | dict | None = None


def clean(m: dict) -> dict:
    content = m.get("content") or ""
    if isinstance(content, list):  # some clients send content parts
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    if m["role"] == "assistant" and m.get("tool_calls"):
        return toolcalls.assistant_message({**m, "content": content})
    out = {"role": m["role"], "content": content}
    if m["role"] == "tool" and m.get("tool_call_id"):
        out["tool_call_id"] = m["tool_call_id"]
    return out


def chunk(cid: str, model_id: str, delta: dict, finish: str | None = None) -> str:
    """One SSE event. A reply stopped for repeating itself is reported as `length` (the standard way to say
    "ended early"), with `chata_stop` naming the real reason for clients that know it (the chat window)."""
    choice = {"index": 0, "delta": delta, "finish_reason": "length" if finish == REPETITION else finish}
    if finish == REPETITION:
        choice["chata_stop"] = REPETITION
    body = {
        "id": cid,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model_id,
        "choices": [choice],
    }
    return f"data: {json.dumps(body)}\n\n"


def compatible_template(template: str) -> str:
    """OpenVINO's template engine (Minja) rejects `tojson(ensure_ascii=False)`, which some models use."""
    return re.sub(r"tojson\(\s*ensure_ascii\s*=\s*(?:False|false)\s*\)", "tojson", template)


def read_chat_template(model_dir: str) -> str:
    folder = Path(model_dir)
    if (folder / "chat_template.jinja").is_file():
        return (folder / "chat_template.jinja").read_text(encoding="utf-8")
    try:
        config = json.loads((folder / "tokenizer_config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    template = config.get("chat_template", "")
    return template if isinstance(template, str) else ""  # a list means several named templates


def template_supports_tools(template: str) -> bool:
    """A chat template that renders `tools` was written for models trained to call them."""
    return re.search(r"\btools\b", template) is not None


def load_pipeline(model_dir: str, device: str):
    pipe = create_pipeline(model_dir, device)
    template = read_chat_template(model_dir)
    fixed = compatible_template(template)
    if fixed != template:
        pipe.get_tokenizer().set_chat_template(fixed)
        log("patched the chat template (tojson(ensure_ascii=...) is not supported by OpenVINO)")
    return pipe


def create_pipeline(model_dir: str, device: str):
    """Chunked prefill plus a prefix cache, or a plain pipeline if the model does not support them.

    A single huge prefill (a client may send thousands of tokens of prompt and tool definitions) can
    exceed the i915 GPU hang timeout on an iGPU: the driver resets, the pipeline is left broken and
    every later request fails. Chunking avoids that; the prefix cache means the unchanged system
    prompt is not processed again on every turn.

    Vision-language models need `VLMPipeline` (see `layout`); Chata feeds them text only.
    """
    cache = str(paths.kernel_cache_dir())
    kind = ov.VLMPipeline if layout.is_vlm(Path(model_dir)) else ov.LLMPipeline
    try:
        sc = ov.SchedulerConfig()
        sc.dynamic_split_fuse = True
        sc.max_num_batched_tokens = PREFILL_CHUNK
        sc.enable_prefix_caching = True
        sc.cache_size = KV_CACHE_GB
        return kind(model_dir, device, scheduler_config=sc, CACHE_DIR=cache)
    except Exception as e:  # noqa: BLE001 - any failure here just means "use the plain pipeline"
        log(f"chunked prefill unavailable ({str(e).splitlines()[0][:120]}); using the plain pipeline")
        return kind(model_dir, device, CACHE_DIR=cache)


def image_uris(messages: list[dict]) -> list[str]:
    """The `data:` URIs of the images in the last user message (OpenAI `image_url` content parts).

    Only the message being answered carries pictures to the model; earlier ones arrive as text."""
    last = next((m for m in reversed(messages) if m.get("role") == "user"), None)
    content = last.get("content") if last else None
    if not isinstance(content, list):
        return []
    uris = []
    for part in content:
        if isinstance(part, dict) and part.get("type") == "image_url":
            url = part.get("image_url")
            url = url.get("url") if isinstance(url, dict) else url
            if isinstance(url, str) and url.startswith("data:image/"):
                uris.append(url)
    return uris


def decode_image(uri: str):
    """A `data:image/...;base64,...` URI as the RGB tensor OpenVINO GenAI wants."""
    import base64
    import io

    import numpy as np
    import openvino
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(base64.b64decode(uri.partition(",")[2]))) as img:
        rgb = ImageOps.exif_transpose(img).convert("RGB")
    return openvino.Tensor(np.array(rgb, dtype=np.uint8)[None])  # NHWC, batch of one


def run(pipe, history, cfg, streamer=None, images=None):
    """`pipe.generate` for either pipeline kind; VLMPipeline's overloads want keyword arguments."""
    if isinstance(pipe, ov.VLMPipeline):
        kwargs = {"generation_config": cfg}
        if images:
            kwargs["images"] = images
        if streamer is not None:
            kwargs["streamer"] = streamer
        return pipe.generate(history, **kwargs)
    return pipe.generate(history, cfg, streamer)


def opens_thinking(pipe, history) -> bool:
    """True if the chat template already wrote <think> into the prompt (the reply then only has </think>)."""
    try:
        prompt = pipe.get_tokenizer().apply_chat_template(history, add_generation_prompt=True)
    except Exception:  # noqa: BLE001 - unknown means "no reasoning prefix"
        return False
    return prompt.rstrip().endswith(reasoning.OPEN)


def hit_limit(result, limit: int) -> bool:
    """True if generation stopped because it ran out of tokens, not because the model finished."""
    try:
        return result.perf_metrics.get_num_generated_tokens() >= limit
    except Exception:  # noqa: BLE001 - unknown: assume it finished normally
        return False


def first_line(message: str) -> str:
    """The first informative line of an OpenVINO error (they begin with blank or template lines)."""
    lines = [ln.strip() for ln in message.splitlines() if ln.strip()]
    return next((ln for ln in lines if "error" in ln.lower() or "failed" in ln.lower()), lines[0] if lines else "")[:300]


def error_event(e: Exception) -> str:
    """An OpenAI-style error as the last SSE event, so the client reports it rather than showing nothing."""
    message = first_line(str(e)) or type(e).__name__
    body = {"error": {"message": f"Generation failed: {message}", "type": "server_error"}}
    return f"data: {json.dumps(body)}\n\ndata: [DONE]\n\n"


# Sampling for a model whose generation_config.json sets none. Decoding greedily makes small models repeat
# themselves forever (Qwen3.5 did, inside its reasoning). Values are Qwen's own recommendation for thinking
# and for plain replies (Qwen/Qwen3.5-4B model card); presence_penalty is what discourages the repeating.
THINKING_SAMPLING = {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "presence_penalty": 1.5}
PLAIN_SAMPLING = {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "presence_penalty": 1.5}


def apply_default_sampling(cfg, thinking: bool) -> bool:
    """Switch a greedy config to sampling; True if it did. Call only when the client asked for nothing."""
    if cfg.do_sample:
        return False  # the model's own config already samples (e.g. LFM3: temperature, repetition penalty)
    cfg.do_sample = True
    for name, value in (THINKING_SAMPLING if thinking else PLAIN_SAMPLING).items():
        setattr(cfg, name, value)
    return True


def tool_names(tools: list[dict] | None) -> set[str]:
    return {t.get("function", {}).get("name", "") for t in tools or []}


def build_app(model_dir: str, model_id: str, device: str) -> FastAPI:
    pipe = load_pipeline(model_dir, device)
    supports_tools = template_supports_tools(read_chat_template(model_dir))
    takes_images = layout.supports_images(Path(model_dir))
    specials = special.special_tokens(model_dir)
    keeps_markup = bool(specials & special.MARKUP)
    if keeps_markup:
        log("the model writes markup as special tokens; keeping it while decoding")
    lock = threading.Lock()
    app = FastAPI()

    def generate(req: ChatReq, streamer=None, on_start=None):
        nonlocal pipe
        # Start from the model's generation_config.json: its recommended sampling matters, small
        # models fall into repetition loops with a low temperature.
        cfg = pipe.get_generation_config()
        # Clients may ask for 100k+; at local speeds a runaway reply would block the server for hours.
        cfg.max_new_tokens = min(req.max_tokens or MAX_NEW_TOKENS, MAX_NEW_TOKENS)
        if req.temperature is not None:
            cfg.do_sample = req.temperature > 0
            if cfg.do_sample:
                cfg.temperature = req.temperature
        if req.top_p is not None and cfg.do_sample:
            cfg.top_p = req.top_p
        history = ov.ChatHistory([clean(m) for m in req.messages])
        uris = image_uris(req.messages)
        if uris and not takes_images:
            raise ValueError("This model cannot take images. Pick a vision-language model (e.g. Qwen3.5, Gemma 4).")
        images = [decode_image(u) for u in uris]
        if req.tools and req.tool_choice != "none":
            history.set_tools(req.tools)
        guard = loops.LoopGuard()
        markup = special.Filter(specials) if keeps_markup else None
        written: list[str] = []  # the reply as filtered; only used when `markup` is

        def guarded(tok: str):
            """Stop a model that repeats itself; otherwise defer to the caller's streamer."""
            written.append(tok)
            status = streamer(tok) if streamer else None
            if guard.feed(tok):
                return ov.StreamingStatus.STOP
            return ov.StreamingStatus.RUNNING if status is None else status

        with lock:
            try:
                thinking = opens_thinking(pipe, history)
                if on_start:
                    on_start(thinking)
                if req.temperature is None and apply_default_sampling(cfg, thinking):
                    log("model has no sampling settings; using the recommended defaults instead of greedy decoding")
                if markup is None:
                    result = run(pipe, history, cfg, guarded, images)
                    text = str(result)
                else:
                    def filtered(raw: str):
                        piece = markup.feed(raw)
                        return guarded(piece) if piece else ov.StreamingStatus.RUNNING

                    raw_streamer = ov.TextStreamer(pipe.get_tokenizer(), filtered, {"skip_special_tokens": False})
                    result = run(pipe, history, cfg, raw_streamer, images)
                    if tail := markup.flush():
                        guarded(tail)
                    text = "".join(written)
                if guard.hit:
                    log("stopped: the model was repeating itself")
                return result, cfg.max_new_tokens, guard.hit, text
            except Exception as e:
                message = str(e)
                log(f"generation failed: {first_line(message)}")
                if any(k in message for k in DEVICE_ERRORS):
                    # After a device error (e.g. a GPU reset) the pipeline stays broken: start over.
                    log("reloading the model")
                    pipe = load_pipeline(model_dir, device)
                raise

    @app.get("/health")
    def health():
        return {"status": "ok", "model": model_id, "device": device, "tools": supports_tools, "images": takes_images}

    @app.get("/v1/models")
    def models():
        return {"object": "list", "data": [{"id": model_id, "object": "model", "owned_by": "local"}]}

    @app.post("/v1/chat/completions")
    async def chat(req: ChatReq):
        cid = "chatcmpl-" + uuid.uuid4().hex[:12]
        with_tools = bool(req.tools) and req.tool_choice != "none"

        if not req.stream:
            opened: list[bool] = []
            result, limit, looped, text = await run_in_threadpool(generate, req, None, opened.append)
            thinking, text = reasoning.split(text, thinking=bool(opened and opened[0]))
            calls: list[dict] = []
            if with_tools:
                text, calls = toolcalls.parse(text, tool_names(req.tools))
            message = {"role": "assistant", "content": text}
            if thinking:
                message["reasoning_content"] = thinking
            if calls:
                message["tool_calls"] = calls
            return {
                "id": cid,
                "object": "chat.completion",
                "created": int(time.time()),
                "model": model_id,
                "choices": [
                    {"index": 0, "finish_reason": "tool_calls" if calls else (
                        "length" if looped or hit_limit(result, limit) else "stop"),
                     "message": message, **({"chata_stop": REPETITION} if looped else {})}
                ],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            }

        loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue()
        abandoned = threading.Event()  # the client left; stop so the next request is not blocked

        splitter = reasoning.Splitter()

        def put(item) -> None:
            loop.call_soon_threadsafe(q.put_nowait, item)

        def on_token(tok: str):
            for piece in splitter.feed(tok):
                put(piece)
            return ov.StreamingStatus.STOP if abandoned.is_set() else ov.StreamingStatus.RUNNING

        async def next_item():
            """A (kind, text) piece, an Exception, None at the end, or a quiet tick after a second."""
            try:
                return await asyncio.wait_for(q.get(), 1)
            except TimeoutError:
                return QUIET

        def delta(kind: str, text: str) -> dict:
            return {"reasoning_content" if kind == reasoning.REASONING else "content": text}

        async def tool_events():
            # Text streams as it arrives; from the first tool-call marker on, the rest is held
            # because a call is only recognisable once complete.
            full, pending, held, streamed, finish = [], "", "", False, "stop"
            in_call = False
            offered = tool_names(req.tools)
            last_sent = time.monotonic()
            while (item := await next_item()) is not None:
                if isinstance(item, Exception):
                    yield error_event(item)
                    return
                kind, tok = item
                if kind == FINISH:
                    finish = tok
                elif kind == reasoning.REASONING:
                    yield chunk(cid, model_id, delta(kind, tok))
                    last_sent = time.monotonic()
                elif tok and not in_call:
                    full.append(tok)
                    pending += tok
                    cut = min((i for i in map(pending.find, toolcalls.MARKERS) if i >= 0), default=-1)
                    if cut >= 0:
                        out, held, pending, in_call = pending[:cut], pending[cut:], "", True
                    elif not streamed and pending.lstrip().startswith("{"):
                        out = ""  # may be a call written as bare JSON: decide when it is complete
                    else:
                        keep = toolcalls.partial_marker_len(pending)
                        out, pending = pending[:len(pending) - keep], pending[len(pending) - keep:]
                    if out:
                        streamed = True
                        yield chunk(cid, model_id, {"content": out})
                        last_sent = time.monotonic()
                elif tok:
                    full.append(tok)
                    held += tok
                if time.monotonic() - last_sent >= KEEPALIVE_S:
                    yield ": keepalive\n\n"  # keeps client timeouts from firing while it generates
                    last_sent = time.monotonic()
            text, calls = toolcalls.parse("".join(full), offered)
            if not streamed and (not calls or not in_call):
                if text:  # what is left without the calls: nothing for a call written as bare JSON
                    yield chunk(cid, model_id, {"content": text})
            elif held + pending and (not calls or not in_call):
                yield chunk(cid, model_id, {"content": held + pending})  # nothing, or it only looked like a call
            if calls:
                deltas = [{"index": i, **c} for i, c in enumerate(calls)]
                yield chunk(cid, model_id, {"tool_calls": deltas})
            yield chunk(cid, model_id, {}, "tool_calls" if calls else finish)
            yield "data: [DONE]\n\n"

        def worker():
            started, first, n = time.monotonic(), None, 0

            def counting(tok: str):
                nonlocal first, n
                first = first or time.monotonic()
                n += 1
                return on_token(tok)

            log(f"request: {len(req.messages)} messages, {len(req.tools or [])} tools, "
                f"{len(json.dumps(req.messages))} chars, stream")
            try:
                result, limit, looped, _ = generate(req, counting, splitter.start)
                for piece in splitter.flush():
                    put(piece)
                if looped:
                    put((FINISH, REPETITION))
                elif hit_limit(result, limit):
                    put((FINISH, "length"))
            except Exception as e:  # noqa: BLE001 - reported to the client instead of an empty reply
                put(e)
            finally:
                end = time.monotonic()
                if first:
                    log(f"done: first token after {first - started:.1f}s, {n} tokens, "
                        f"{n / max(end - first, 1e-3):.1f} tok/s{' (client left)' if abandoned.is_set() else ''}")
                else:
                    log(f"done: no tokens after {end - started:.1f}s")
                put(None)

        async def events():
            threading.Thread(target=worker, daemon=True).start()
            try:
                yield chunk(cid, model_id, {"role": "assistant"})
                if with_tools:
                    async for line in tool_events():
                        yield line
                    return
                finish = "stop"
                while (item := await q.get()) is not None:
                    if isinstance(item, Exception):
                        yield error_event(item)
                        return
                    if item[0] == FINISH:
                        finish = item[1]
                        continue
                    yield chunk(cid, model_id, delta(*item))
                yield chunk(cid, model_id, {}, finish)
                yield "data: [DONE]\n\n"
            finally:
                abandoned.set()

        return StreamingResponse(events(), media_type="text/event-stream")

    return app


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model-dir", required=True)
    p.add_argument("--model-id", required=True)
    p.add_argument("--device", help="OpenVINO device; default: GPU if there is one, else CPU")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args()
    # The model loads before the port opens, so a reachable /health means "ready".
    device = a.device
    if not device:
        import openvino

        device = "GPU" if "GPU" in openvino.Core().available_devices else "CPU"
    uvicorn.run(build_app(a.model_dir, a.model_id, device), host=a.host, port=a.port)


if __name__ == "__main__":
    main()
