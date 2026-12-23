# Development

[Documentation index](README.md)

`CLAUDE.md` in the repository root records the architecture and the rules learned from real bugs.

## Layout

| Folder | Contents |
|---|---|
| `chata/core` | Paths, settings, child processes |
| `chata/system` | Hardware detection and capacity estimates |
| `chata/models` | Hugging Face search, downloads, integrity checks |
| `chata/llm` | Tool calls, special tokens, reasoning, repetition guard |
| `chata/server` | The OpenAI-compatible server (a separate process) |
| `chata/chat` | Sessions, attachments, web search, tool permissions |
| `chata/ui` | The Qt interface; the only package that imports Qt |

Tests live in a `__tests__` folder inside each package.

```bash
uv run pytest
```

## Translations

`.ts` sources and compiled `.qm` files are committed. The source language is English (US).

```bash
uv run pyside6-lupdate $(find chata -name '*.py') -no-obsolete -ts chata/i18n/chata_<locale>.ts
uv run pyside6-linguist chata/i18n/chata_<locale>.ts
uv run pyside6-lrelease chata/i18n/chata_<locale>.ts -qm chata/i18n/chata_<locale>.qm
```

## Building

```bash
uv run --group build pyinstaller --noconfirm packaging/chata.spec   # result in dist/chata
```

## CI and releases

- Pull requests to `master` are built and tested (`.github/workflows/build-and-test.yml`).
- A push to `master` runs the tests, computes the next version from
  [Conventional Commits](https://www.conventionalcommits.org/), creates a GitHub release and attaches builds for Linux
  (x86-64 and ARM64), macOS (Apple silicon) and Windows (`.github/workflows/release.yml`).
- Use `feat:`, `fix:`, `docs:`, and `feat!:` or a `BREAKING CHANGE:` footer for a major bump.
