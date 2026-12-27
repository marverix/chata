<p align="center">
  <img src="docs/images/banner.png" alt="Chata: a local AI that lives on your own computer" width="100%">
</p>

<p align="center">
  <a href="https://github.com/marverix/chata/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/marverix/chata?style=flat-square"></a>
  <a href="https://github.com/marverix/chata/actions/workflows/release.yml"><img alt="Build" src="https://img.shields.io/github/actions/workflow/status/marverix/chata/release.yml?branch=master&style=flat-square"></a>
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue?style=flat-square"></a>
  <img alt="Platforms: Linux, macOS and Windows" src="https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey?style=flat-square">
  <img alt="Python 3.14+" src="https://img.shields.io/badge/python-3.14%2B-3776AB?style=flat-square">
</p>

<p align="center">
  <b>Chata</b> is a small tray app that runs a large language model on your own computer (Intel or ARM64) with
  <a href="https://github.com/openvinotoolkit/openvino.genai">OpenVINO</a>, gives you a chat window,
  and serves the model over an OpenAI-compatible API.
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#features">Features</a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="docs/api.md">API</a>
</p>

<p align="center">
  <img src="docs/images/chat.png" alt="The Chata chat window with an answer that cites a web source" width="90%">
</p>

## Features

| | |
|---|---|
| **Knows your machine** | Detects the processor, memory and GPU, and estimates which models will run comfortably and how fast. |
| **Model library** | Search Hugging Face, download with progress and cancel, verify files, start a model with one click. |
| **Chat** | Saved conversations, Markdown tables and lists, collapsible reasoning. |
| **Files** | Attach text, PDF, Office and OpenDocument files and ask about them. |
| **Folder access** | Let the model search and read one folder you choose (read only, off by default). |
| **Documents** | The model can prepare a Word, OpenDocument, Markdown or text file; you preview it and choose where to save it. |
| **File conversion** | Converts documents with pandoc, installed on demand; you choose where the result is saved. |
| **Images** | Attach, paste or drop pictures when the model can see (vision-language models). |
| **Web search, on your terms** | Allow Wikipedia and/or LangSearch; the model decides when to search and cites its sources. |
| **Pages and downloads** | The model can read pages it found, and fetch a file after you confirm it. |
| **Stays out of the way** | Lives in the tray, shows when an answer is being written, and notifies you when it is ready. |
| **Local API** | `http://127.0.0.1:<port>/v1` (random port, or a fixed one you choose), compatible with the OpenAI chat completions format, with streaming and tool calls. |
| **Two languages** | English and Polish. |

## Requirements

| System | Processor | Runs on |
|---|---|---|
| Linux x86-64 | Intel | CPU, Intel GPU |
| Windows x86-64 | Intel | CPU, Intel GPU |
| macOS 14 or newer | Apple silicon | CPU only |
| Linux ARM64 (glibc 2.39+, e.g. Ubuntu 24.04) | any 64-bit ARM | CPU only |

Intel Macs, Windows on ARM and other x86 processors are not supported. Only Linux x86-64 has been tried on a
real computer; the macOS, Linux ARM64 and Windows versions have not been.

- At least 4 GB of RAM; 16 GB or more is much more comfortable.
- Disk space for models (roughly 0.5 to 10 GB each).

## Quick start

**Ready-made build.** Download the archive for your system from the
[releases page](https://github.com/marverix/chata/releases), unpack it and run it
(see [Installation](docs/installation.md)). On Linux also install `libxcb-cursor0`.

**From source** (Python 3.14+ and [uv](https://docs.astral.sh/uv/)):

```bash
git clone https://github.com/marverix/chata.git
cd chata
uv sync
uv run chata
```

Then open **Models**, download a model marked *Comfortable*, and press **Use**.
The full walkthrough is in [Getting started](docs/getting-started.md).

## Screenshots

| Dashboard | Models |
|---|---|
| <img src="docs/images/dashboard.png" alt="Dashboard: hardware, server state and estimate"> | <img src="docs/images/models.png" alt="Models: installed models and search results with speed estimates"> |

| Images in the chat | Settings |
|---|---|
| <img src="docs/images/chat-images.png" alt="A conversation about an attached picture"> | <img src="docs/images/settings.png" alt="Settings: language, server, images, Hugging Face token"> |

## API

<img src="docs/images/banner-api.png" alt="One local server, any OpenAI-compatible client" width="100%">

```bash
# with the fixed port 8000 set in Settings
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "Hello!"}]}'
```

See the [API guide](docs/api.md) for streaming, images, tools and limits.

## Privacy

Models run on your computer and conversations are stored there. Chata goes online to search for and download
models on Hugging Face, and to search the web **only** with the engines you allowed in the chat's tools menu.
Details: [Configuration and data](docs/configuration.md#what-leaves-your-computer).

## Contributing

See [Development](docs/development.md) for the layout, tests, translations and releases.

## License

[Apache 2.0](LICENSE). Model logos belong to their owners and are only used to identify models. The bundled
Nunito font is under the SIL Open Font License. Each model has its own license; check it on Hugging Face.
