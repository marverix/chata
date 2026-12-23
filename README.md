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
The model search lists OpenVINO text models and vision-language models such as Qwen3.5. For those, the chat lets you attach images.
Settings and chat sessions live in the per-user config and data dirs.

## Download
Ready-to-run builds are attached to every [release](https://github.com/marverix/chata/releases): unpack
`chata-<version>-linux-x86_64.tar.gz` or `chata-<version>-windows-x86_64.zip` and start `chata` (`chata.exe`).
On Linux the Qt interface needs `libxcb-cursor0` (`sudo apt install libxcb-cursor0`).

## Releases and CI
- Pull requests to `master` are built and tested (`.github/workflows/ci.yml`).
- A merge to `master` runs the same checks, then works out the next version from
  [Conventional Commits](https://www.conventionalcommits.org/) (`cdqag/action-semver@v2`), creates the GitHub
  release and attaches PyInstaller builds for Linux and Windows (`.github/workflows/release.yml`).
- Use commit messages like `feat: ...`, `fix: ...`, and `feat!: ...` or a `BREAKING CHANGE:` footer for a
  major bump. With squash merges the pull request title becomes the commit message, so write it that way.
- Local build: `uv run --group build pyinstaller --noconfirm packaging/chata.spec` (result in `dist/chata`).

## Web search in the chat
Open the tools menu (wrench button next to Send) and allow Wikipedia and/or LangSearch. The model then decides
itself when to search and where; Chata lists the sources under the answer. Wikipedia works without a key
(encyclopedic knowledge only); LangSearch (free API key from Settings, no card) covers the whole web. Your
message text is sent only to the engines you allowed.

## Translations
Qt Linguist (`.ts` sources, compiled `.qm` are committed). To update or add a language:
```bash
uv run pyside6-lupdate $(find chata -name '*.py') -no-obsolete -ts chata/i18n/chata_<locale>.ts
uv run pyside6-linguist chata/i18n/chata_<locale>.ts      # translate
uv run pyside6-lrelease chata/i18n/chata_<locale>.ts -qm chata/i18n/chata_<locale>.qm
```
Source language is English (US); `chata_pl` is Polish.

## Layout
- `system/`: `hardware.py`, `estimate.py`: detection and capacity estimates (pure logic, tested)
- `models/`: `hf.py`, `downloader.py`: model search, download, integrity checks
- `server/`: the OpenAI-compatible server, run as a subprocess by `ui/server_manager.py`
- `ui/`: pages (`ui/pages/`), look and widgets (`ui/kit/`), the main window; `app.py` builds the tray

## Tests
```bash
uv run pytest
```
