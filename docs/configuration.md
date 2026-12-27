# Configuration and data

[Documentation index](README.md)

![Settings page](images/settings.png)

## Settings page

| Setting | Meaning |
|---|---|
| Language | System default, English or Polish. Applies after a restart. |
| Server port | A random free port between 51000 and 52000 (default), or a fixed one. |
| Listen on all network interfaces | Off by default. On: the server binds `0.0.0.0`, see the warning below. |
| Keep a copy of attached images | On: a copy lives in Chata's data folder. Off: only the path is remembered. |
| Shrink large images | Limits the longer side to 1024 px; much faster on a GPU. |
| Hugging Face token | Optional, for gated models and higher rate limits. Checked when saved. |

Server settings apply the next time the server starts.

> **Warning:** listening on all network interfaces makes the server available to your whole network. It has no
> password and no encryption, so anyone who can reach your computer can use the model. Use it at your own risk.

The text size of the conversation is set with the button above the chat.

## Tools tab

![Tools page](images/tools.png)

| Setting | Meaning |
|---|---|
| LangSearch API key | Enables LangSearch in the chat's tools menu. |
| File conversion | Installs or removes [pandoc](chat.md#converting-files). |

Which tools a chat may use is chosen in [the chat](chat.md#tools-of-a-chat), not here.

## The settings file

`settings.json` in the configuration folder keeps all of the above. Edit it while Chata is closed, and keep the other entries.

## Where files live

| What | Linux | macOS | Windows |
|---|---|---|---|
| Settings | `~/.config/chata/settings.json` | `~/Library/Application Support/chata/` | `%LOCALAPPDATA%\chata\chata\` |
| Chats, image copies, pandoc | `~/.local/share/chata/` | `~/Library/Application Support/chata/` | `%LOCALAPPDATA%\chata\chata\` |
| Models and caches | `~/.cache/chata/` | `~/Library/Caches/chata/` | `%LOCALAPPDATA%\chata\chata\Cache\` |

The settings file holds your keys as plain text; on Linux and macOS only your user can read it. Do not share it.

## What leaves your computer

| When | Where | What |
|---|---|---|
| Opening the model page, searching, downloading | Hugging Face | Search words, file requests, your token if set |
| Web search you allowed | Wikipedia or LangSearch | The search query or your message |
| Opening a page or downloading a file you allowed | The site in the address | A web request (your IP address) |
| Installing pandoc | GitHub | A file request |

Conversations, pictures and answers are otherwise processed and stored locally.

## Removing Chata

Delete the program folder and the three folders above.
