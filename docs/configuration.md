# Configuration and data

[Documentation index](README.md)

![Settings page](images/settings.png)

## Settings page

| Setting | Meaning |
|---|---|
| Language | System default, English or Polish. Applies after a restart. |
| LangSearch API key | Enables LangSearch in the chat's tools menu. |
| Keep a copy of attached images | On: a copy lives in Chata's data folder. Off: only the path is remembered. |
| Shrink large images | Limits the longer side to 1024 px; much faster on a GPU. |
| Hugging Face token | Optional, for gated models and higher rate limits. Checked when saved. |

## The settings file

`settings.json` also holds what has no field in the window, such as the server port:

```json
{
  "port": 8000
}
```

Edit it while Chata is closed, and keep the other entries.

## Where files live

| What | Linux | macOS | Windows |
|---|---|---|---|
| Settings | `~/.config/chata/settings.json` | `~/Library/Application Support/chata/` | `%LOCALAPPDATA%\chata\chata\` |
| Chats and image copies | `~/.local/share/chata/` | `~/Library/Application Support/chata/` | `%LOCALAPPDATA%\chata\chata\` |
| Models and caches | `~/.cache/chata/` | `~/Library/Caches/chata/` | `%LOCALAPPDATA%\chata\chata\Cache\` |

The settings file holds your keys as plain text; on Linux and macOS only your user can read it. Do not share it.

## What leaves your computer

| When | Where | What |
|---|---|---|
| Opening the model page, searching, downloading | Hugging Face | Search words, file requests, your token if set |
| Web search you allowed | Wikipedia or LangSearch | The search query or your message |

Conversations, pictures and answers are otherwise processed and stored locally.

## Removing Chata

Delete the program folder and the three folders above.
