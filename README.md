# Chata

A small tray app that runs a local LLM on Intel hardware (OpenVINO) and serves it
over an OpenAI-compatible API. Includes a minimal chat window.

Supports Windows and Linux on Intel processors. macOS is not supported yet.

## Run
```bash
uv sync
uv run chata
```
Models are cached in the per-user cache dir (`~/.cache/chata/models` on Linux).
Settings and chat sessions live in the per-user config and data dirs.

## Web search in the chat
Tick "Search the web" next to the message box. Chata searches for your message, gives the results to the
model and lists the sources under the answer. Wikipedia works without a key (encyclopedic knowledge only); Brave Search (API key)
can be chosen in Settings. Your message is sent to the selected search engine while the toggle is on.

## Translations
Qt Linguist (`.ts` sources, compiled `.qm` are committed). To update or add a language:
```bash
uv run pyside6-lupdate src/chata/*.py src/chata/ui/*.py -ts src/chata/i18n/chata_<locale>.ts
uv run pyside6-linguist src/chata/i18n/chata_<locale>.ts      # translate
uv run pyside6-lrelease src/chata/i18n/chata_<locale>.ts -qm src/chata/i18n/chata_<locale>.qm
```
Source language is English (US); `chata_pl` is Polish.

## Layout
- `hardware.py`, `estimate.py`: detection and capacity estimates (pure logic, tested)
- `hf.py`, `downloader.py`: model search, download, integrity checks
- `server.py`: the OpenAI-compatible server, run as a subprocess by `server_manager.py`
- `ui/`: dashboard, models, chat pages and the main window; `app.py` builds the tray

## Tests
```bash
uv run pytest
```
