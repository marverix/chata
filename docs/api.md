# API

[Documentation index](README.md)

![One local server](images/banner-api.png)

While the server runs, it listens on `http://127.0.0.1:<port>/v1`. The dashboard shows the address. By default the
port is a random free one between 51000 and 52000, new at every start; to point other programs at Chata, choose a
fixed port in [Settings](configuration.md#settings-page). The examples below assume the fixed port 8000. No API key is needed; clients that insist on
one accept any text.

| Endpoint | Purpose |
|---|---|
| `GET /health` | `status`, `model`, `device`, `tools`, `images` |
| `GET /v1/models` | The loaded model |
| `POST /v1/chat/completions` | Chat completions, streaming or not |

## Chat

```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "Hello!"}], "max_tokens": 200}'
```

With the OpenAI Python library (`pip install openai`):

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="unused")
stream = client.chat.completions.create(
    model="Qwen3.5-4B-int4-ov",  # the loaded model answers whatever is named here
    messages=[{"role": "user", "content": "Hello!"}],
    stream=True,
)
for chunk in stream:
    print(chunk.choices[0].delta.content or "", end="")
```

Supported request fields: `messages`, `stream`, `max_tokens`, `temperature`, `top_p`, `tools`, `tool_choice`.

- **Reasoning** arrives separately as `reasoning_content`.
- **Tools** are returned as OpenAI `tool_calls`, for models whose template supports them.
- **Images** are `image_url` parts with a `data:image/...;base64,` URI, in the last user message only. Remote
  URLs are not fetched.

## Limits

- One generation at a time; other requests wait.
- At most 8192 new tokens per reply.
- `usage` token counts are always zero.
- The server accepts local connections only and has no authentication.

## Running the server without the app

```bash
uv run python -m chata.server --model-dir DIR --model-id ID --device GPU --port 8000
```

`--host` changes the listening address. Since there is no authentication, do not expose it to a network you do
not trust.
