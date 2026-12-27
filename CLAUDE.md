# CLAUDE.md

Guidance for Claude Code (and humans) working on **Chata**: a small cross-platform tray app that
runs a local LLM via OpenVINO (Intel x86-64, Apple silicon, ARM64 Linux) and serves it over an OpenAI-compatible API,
plus a minimal chat window. See `README.md` for the user-facing overview and `docs/`
for the guides; update them (and the screenshots in `docs/images/`) when behavior or the look changes.

## Language

- **Code, comments, docstrings, commit messages, PR descriptions, docs: English.**
- **UI strings in source: English (US).** Translations live in the Qt Linguist files
  (`chata/i18n/chata_<locale>.ts`); Polish (`pl`) is the only translation so far.
- **Talk to each person in the language they use.** The maintainer writes Polish; others may write
  English. Don't switch the code or docs language to match the conversation.
- Don't use pronouns for people unless stated; default to they/them.

## Commands

```bash
uv sync                      # create .venv (Python >= 3.14 is required)
uv run chata                 # start the app (needs a display; tray + window)
uv run pytest                # tests (pure logic, no GUI, no model needed)
uv run python -m chata.server --model-dir DIR --model-id ID --device GPU --port 8000   # server alone
```

Translations (`.qm` files are committed, rebuild them after changing `.ts`):

```bash
uv run pyside6-lupdate $(find chata -name '*.py') -no-obsolete -ts chata/i18n/chata_<locale>.ts
uv run pyside6-lrelease chata/i18n/chata_<locale>.ts -qm chata/i18n/chata_<locale>.qm
```

Every user-visible string must go through `self.tr(...)` / `QApplication.translate`, and a new
string needs a Polish entry in `chata_pl.ts` (then `lrelease`). Check there are no `unfinished`
entries before finishing.

## Architecture

Three kinds of processes; keep their boundaries.

1. **GUI process** (`app.py`, `ui/`): PySide6. `Launcher` detects hardware in a worker thread, then
   builds the main window and the tray icon. Closing the window hides to the tray.
2. **Server process** (`server/`): FastAPI + OpenVINO GenAI, started and watched by
   `ui/server_manager.py` (`QProcess`, health polling). The GUI never loads a model itself.
3. **Download process** (`models/fetch.py`, driven by `models.downloader.fetch`): a killable child that runs
   `snapshot_download`; it reports JSON lines on stdout. It is a subprocess because hf-xet threads
   cannot be interrupted from Python, which made in-process cancel impossible.

Package layout (`chata/`). Each package has one job; put new code where its job is, and keep the
Qt-free packages (`core`, `system`, `models`, `llm`, `chat`, `server`) free of Qt imports. `ui/` is the only
place that imports Qt. Tests live next to the code they test, in a `__tests__/` folder of each package (with an `__init__.py`).

| Package / module | Role |
|---|---|
| `app.py` | GUI entry: `Launcher` (hardware detection, then window and tray) |
| `core/paths.py` | Per-user dirs via `platformdirs` |
| `core/settings.py` | JSON settings (HF token, language, port, search engine and key...) |
| `core/network.py` | Bind address, the random port range, free port check |
| `core/launch.py` | How child processes start (`python -m ...` from source, `--chata-module` when frozen) |
| `system/hardware.py` | Detect CPU, RAM, OpenVINO devices, memory bandwidth; which platforms are supported (`unsupported_platform`) |
| `system/estimate.py` | Capacity model: what fits, expected tokens/s, `comfortable_max_params` |
| `models/hf.py` | Hugging Face search (OpenVINO org by default), name parsing, filters/sorts |
| `models/downloader.py` | Cache layout, manifest, size/hash verification, repair, delete |
| `models/fetch.py` | The killable download child process (`python -m chata.models.fetch`) |
| `models/families.py` | Model family from the start of the repo name (`Qwen3.5-...` → `qwen`), picks the logo in `assets/models/` |
| `models/layout.py` | Text model (`openvino_model.xml`, `LLMPipeline`) vs vision-language model (`openvino_language_model.xml`, `VLMPipeline`); `supports_images` = it also has a vision encoder |
| `llm/toolcalls.py` | Parse model-written tool calls into OpenAI `tool_calls` |
| `llm/special.py` | Keep markup written as special tokens (Gemma 4, gpt-oss...) while decoding, drop the rest |
| `llm/reasoning.py` | Split `<think>` reasoning from answers (shared by server and chat) |
| `llm/loops.py` | Detect a model stuck repeating itself (`LoopGuard`), used by the server to stop it |
| `server/api.py` | FastAPI + OpenVINO GenAI server; `python -m chata.server` runs it (`server/__main__.py`) |
| `chat/tools.py` | What the model may use in a chat (`ChatTools`) and the search engine permissions, shown in the chat's tools menu |
| `chat/websearch.py` | Chat web search: Wikipedia (no key) or LangSearch API; builds the prompt with results |
| `chat/web.py` | `open_page` and `download_file`: which addresses are allowed, fetching, HTML to text (no Qt) |
| `chat/sessions.py` | SQLite chat sessions (messages keep the paths of their images) |
| `chat/folder.py` | The model's read-only folder tools (`list_files`, `search_files`, `read_file`) and their limits (no Qt) |
| `chat/export.py` | The `save_document` tool: names, Markdown to DOCX and ODT (no Qt) |
| `chat/pandoc.py` | The `convert_file` tool: installing the pinned pandoc and running it (no Qt) |
| `chat/formats.py` | The text inside a file: plain text, PDF, RTF, DOCX/XLSX/PPTX, ODT/ODS/ODP (no Qt) |
| `chat/documents.py` | Attached files: share the size budget, build the prompt (no Qt) |
| `chat/attachments.py` | Attached images: copy or reference, shrink and encode for the model, thumbnails (Pillow, no Qt) |
| `ui/server_manager.py` | GUI side of the server: `QProcess`, health polling, state signals |
| `ui/chat_worker.py` | The thread for one answer: streaming, running the model's tools, asking the page for approval |
| `ui/language.py` | Discover and install Qt translators |
| `ui/main_window.py`, `ui/markdown.py`, `ui/workers.py` | Main window, Markdown rendering of the transcript, `Worker` thread |
| `ui/pages/` | One module per tab: `dashboard`, `models`, `chat`, `tools`, `settings` |
| `ui/kit/` | Look and shared widgets: `theme` (colors, font, QSS), `transcript` (chat bubbles), `icons` (line icons, status mark), `nav` (`NavStack`), `widgets` (`Card`, `chip`), `attachment_bar` (pictures and files waiting to be sent), `removable_list` (rows with a trash can on hover) |

## Rules that came from real bugs

- **Qt signals carry 32-bit ints.** Use `Signal(object, object)` for byte counts; `Signal(int, int)`
  overflowed on large models.
- **Never show a modal dialog without buttons** (the startup splash once froze the whole UI).
  Use a non-modal widget.
- **Don't call `QThread.quit()` from the worker thread** or rely on it for shutdown. Use queued
  signals to a slot owned by the long-lived object.
- **Integrity is manifest-based.** A model counts as installed only if `.chata-manifest.json`
  matches the files on disk (quick = sizes, deep = sha256 from the Hub). Killing a download must
  never leave a model that looks complete.
- **The server handles one generation at a time** (pipeline lock). A client that disconnects must
  stop its generation (`abandoned` event + `StreamingStatus.STOP`), otherwise every later request
  queues behind it.
- **Never prefill a long prompt in one pass on an iGPU.** API clients may send thousands of tokens per
  request; one big prefill exceeds the i915 hang timeout (`dmesg`: `Fence expiration time out`), the
  GPU resets, OpenCL reports `CL_OUT_OF_RESOURCES` / `clWaitForEvents -14`, and the pipeline stays
  broken. `server.load_pipeline` uses chunked prefill (`dynamic_split_fuse`) plus a prefix cache,
  and `generate` reloads the pipeline after any failure.
- **Vision-language models (Qwen3.5, Qwen3-VL, Gemma 3/4 ...) need `VLMPipeline`.** The Hub files them under
  `image-text-to-text` and they have no `openvino_model.xml`; `LLMPipeline` loads them but fails on the first
  request (`Port for tensor name input_ids was not found`). `server.create_pipeline` picks the class from
  `layout.is_vlm`, `server.run` hides that its `generate` wants keyword arguments, and `hf.search` queries
  both pipeline tags. Images: see "Images in the chat" below. Checked on Qwen3.5-0.8B (CPU) and Qwen3.5-4B-int4 (iGPU:
  chat, tools, reasoning, 6k-token prompt without a GPU reset); other families are untested.
- **Errors must reach the client.** A generation exception becomes an SSE `error` event (or HTTP 500),
  never an empty reply: a client can only report that the response was empty, which hides the real cause.
- **Greedy decoding makes small models loop forever.** Qwen3.5's `generation_config.json` sets no sampling,
  so it was decoded greedily and repeated its reasoning until the token cap. `server.apply_default_sampling`
  switches such a config to Qwen's recommended sampling (with `presence_penalty`), unless the model's own
  config samples (LFM3 does) or the client sent a temperature. `loops.LoopGuard` is the safety net: it
  stops a reply whose tail is one block repeated; the server reports `finish_reason: "length"` plus
  `chata_stop: "repetition"`, and the chat shows its own notice. Both are tuned on Qwen3.5-0.8B only.
- **Streaming responses must send bytes regularly.** While the prompt is being processed the server
  emits `: keepalive` comments; clients time out on silence.
- **Tool calls**: pass `tools` to the chat template via `ChatHistory.set_tools`, and keep
  `assistant.tool_calls` / `tool` messages in the history (`server.clean`). Models write calls as
  text in their own syntax; `toolcalls.FORMATS` has one entry per syntax (Hermes/Qwen JSON, Qwen XML, LFM
  pythonic, MiniCPM, Gemma 4, gpt-oss, Phi-4-mini, Mistral, Muse, Llama 3 bare JSON). A new family with a new
  syntax means a new entry plus a test.
- **Some models write calls as special tokens, which decoding drops.** Gemma 4 showed a bare
  `call:search_web{query:...}` and nothing was called. When a model's `tokenizer.json` marks any of
  `special.MARKUP` as special (Gemma 4, gpt-oss, Qwen4, MiniCPM5), the server decodes with
  `skip_special_tokens=False` and `llm/special.Filter` drops the rest and turns the model's thought channel
  into `<think>`. Check this flag, not only the template, when adding a family. Checked end to end on
  gemma-4-E2B (CPU); the other formats only against their templates and unit tests.
- **`hf` API quirks**: `expand=usedStorage` is rejected, so model size is parsed from the repo
  name; the `?` size shown in the UI means the name has no `NB` marker.
- **Nothing in the GUI process may start `sys.executable` or use `multiprocessing`**, except through
  `launch.command`. In a frozen build `sys.executable` is Chata itself, so such a child opens a new
  window and repeats the work: `py-cpuinfo` did exactly this in hardware detection and the app forked
  endlessly ("Checking hardware..." windows, `killall` useless). That is why `hardware.cpu_identity`
  reads `/proc/cpuinfo` / the registry itself. The workflow smoke test runs `chata.system.hardware` frozen.
- **Don't use `pkill -f chata.server`** in a shell that itself has "chata" in its command line.
  Kill by PID. SIGTERM does not stop a server mid-generation (uvicorn waits); use SIGKILL.

## Look and feel (GUI)

- Pages are cards and rows, not tables or group boxes: Dashboard = two `Card`s plus an estimate card, Models = a scrolling list of
  `ModelRow` frames (installed first, then search results, each with its own action; a transfer shows its progress bar inside
  its row), Settings = cards. Filters and options are `chip`s.
- Colors and QSS live in `ui/theme.py`; do not hard-code colors in pages, import them from `theme`.
- Buttons that start the server or pick a model are green, the one that stops it is red (`theme.set_tone`, the same
  `OK` / `BAD` colors as the status mark). Other main actions stay ink (`theme.set_primary`).
- "Use" on a model selects it and starts the server (`MainWindow._use_model`); a running or starting server is
  restarted only after a confirmation. A finished download does not change the selected model while the server
  is busy, so the selected model is always the one being served.
- **Buttons that run the same flow look the same, on every page: same icon (and same color).** Starting the server is
  "play" (`Start server` on the dashboard and in the chat banner, `Use` on a model), stopping it is "close", opening
  the chat is the "chat" icon of the navigation. When adding a button, check whether its flow already has one.
- **Only font weights 400 and 700 work.** Qt maps 600 to ExtraLight, and the variable Nunito rendered 700 too
  light, so `assets/fonts/` holds static Regular/Bold instances (OFL, license file included). New assets
  must be listed in `packaging/chata.spec` `datas`.
- QSS cannot set the weight of `QGroupBox::title`: `QGroupBox{font-weight:700}` and reset the children.
- QSS images (check mark, chevron) are rendered to PNG in `paths.ui_cache_dir()` at startup.
- The logo mark is the server status: empty ring = stopped, green glow = running, amber pulse = starting,
  red = failed. The same mark is the window and tray icon. `MainWindow.tabs` is a `NavStack` (name kept).
- While a reply is written `send_btn` is the Stop button (square icon, red on light red). Stopping the server
  keeps its "close" icon: a different flow. `ChatWorker.stop` shuts the socket of the streaming request, which
  ends a blocked read and makes the server abandon the generation; long tools check `cancelled`. A new blocking
  step in the worker must be interruptible the same way.
  The server notices only at the first token: a long prompt is still read to the end (about 110 s for 32k
  characters on the CPU) and the next request waits for it.
- The chat icon in the rail carries a dot (`ChatPage.badge_changed`, `NavStack.set_badge`): blue while an answer is
  being written, green when one has finished unseen, until its session is on screen in the active window. Amber is
  not used here because it means "server starting". If the window has no focus when an answer ends, the tray icon
  also sends a system notification (`ChatPage.answered_away`, `app.py`); it names the chat, never the answer's text,
  and clicking it opens that chat.
- Model logos are PNGs in `assets/models/`, named after the family (`qwen.png`); `models/families.py` matches the start of
  the model name (word boundary, longest prefix, `ALIASES` for Mixtral and friends). To support a family, add a file (96 px,
  org avatar from the Hugging Face API `/api/organizations/<org>/avatar`) and, if needed, an alias. No logo: the line cube.
  The logos belong to their owners and are only used to identify the model.
- The transcript is widgets, not one rich-text document (`ui/kit/transcript.py`): a bubble per message with an avatar,
  the model's logo and name on replies. While a reply is written only its bubble changes (`ChatPage._update_live`);
  do not rebuild the list per token. Every running stage shows `TypingDots`.
- What a tool did stays in the reply: it is stored in the message's `meta` (with the model's name), never only shown
  while running.
- The server binds `127.0.0.1` unless the user ticks "all network interfaces"; it has no authentication, so keep that
  off by default and keep the warning next to it. The port is random (51000-52000) unless fixed; the GUI checks it
  is free first, or the health poll would be answered by another program.
- `lupdate` does not see `self.tr()` inside f-strings; put the call in a variable first.
- GUI changes were checked with offscreen screenshots only, not on a real desktop, HiDPI or Windows.

## Reasoning and Markdown in the chat

- The server sends reasoning as `reasoning_content` deltas, separate from `content` (DeepSeek style;
  many clients understand it). Some templates write `<think>` into the prompt themselves, so the reply has
  only `</think>`; `server.opens_thinking` detects that from the rendered prompt.
- Sessions store replies as `<think>…</think>answer` (`reasoning.compose`); `split_stored` also reads
  older messages that have a bare `</think>`.
- **Never pass `<think>` / `</think>` to the Markdown parser.** A raw closing tag starts an HTML block,
  and every table and list after it rendered empty. The transcript renders reasoning and answer
  separately (`ui/markdown.py`); reasoning is muted and collapsed, a `think:` link toggles it.
- The model is sent earlier answers without their reasoning.
- **While streaming, render Markdown only for finished lines** (`markdown.streaming_html`); the line being
  written goes in as plain text. A half-written table row or list item otherwise renders as an empty
  cell or bullet until the row ends, which looks like broken output.
- **Do not put a small `max_tokens` in the chat request.** Reasoning counts against it, so a thinking model
  could use all of it before writing the answer. The server applies its own cap (`MAX_NEW_TOKENS`) and
  reports `finish_reason: "length"` when it is reached; the chat then shows a "cut off" notice.

## Files in the chat

- The format comes from the extension, else from the content (`formats._kind`). Non-UTF-8
  text is decoded with `charset-normalizer`, limited to `_LEGACY`: with its full list, ISO-8859-2 Polish came out
  wrong. French in cp1252 is still sometimes read as cp1250.
- The text is extracted when the file is attached (`documents.read`) and stored in the user message's
  `meta["files"]`. It goes with **every** later request, unlike pictures, but in one of two forms:
- **A model that can call tools gets only a description** (`documents.describe`: name, type, size, length) and reads
  with `read_attachment` in parts when it needs to (`ChatWorker.brief`). Putting the whole file in the prompt made
  a conversion wait minutes and hung the Iris Xe with Granite at about 31k characters (fence timeout, no error).
  Only a model without tools gets the text (`documents.prompt`). Do not add file text to the tool path.
- Granite often writes a call with only the closing `</tool_call>`; `toolcalls` accepts that as a bare call.
- `documents.MAX_CHARS` (per message) keeps the prefill bearable; several messages with files still add up. The same
  file attached again is only named (`documents.prompt(sent=...)`): retries after Stop used to triple the prompt.
- **A chat with files never searches without asking** (`ChatWorker._may_search`, `guarded`). Small models follow
  instructions hidden in a file and would send its content out (`scripts/tool_eval.py`, case `injection`), and a
  system instruction does not stop them. Any new tool that sends data out must go through the same question.
- The search query comes from `ChatWorker.question` (what the user typed), never from the message content, which
  starts with the file's text.

## Folder tools

- One folder per chat, chosen in the tools menu (`ChatTools.folder`, empty by default), read only. Every path goes
  through `folder._inside` (resolved, inside the root, no hidden parts); a new tool must use it too.
- Offered only to models with tool support, together with the search tools (`ChatWorker._run_with_tool`);
  `MAX_STEPS` and `MAX_ANSWER_CHARS` bound an answer.
- Any folder call sets `guarded`, and the `tool` entries in a reply's `meta` keep later messages guarded.
- Tool results are not re-sent in later turns, only the answer; the model reads again if it needs to.
- Checked end to end on LFM3-1.7B and Qwen3.5-4B (CPU) with tiny files.

## Creating documents

- The model only proposes (`save_document`: name, and content or `copy_of`). The GUI shows the text, then the user
  picks the path in the save dialog. Never let the model choose a path or write without that.
- Off by default (`ChatTools.save`).
- `copy_of` takes the file's own text. LFM3 retyped a file instead and lost a Polish letter, hence the hint appended
  to `read_file` results (`export.copy_hint`) and the line in the preview saying where the text came from.
- Model-written text is Markdown with line breaks kept; copied text is kept line by line unless it is `.md`.

## Converting files

- **Conversion is pandoc's job, even where the model could do it** (models are very slow at it). While `convert_file`
  is offered, `save_document` has no `copy_of` and `read_file` results hint at `convert_file`.
- The model names a source (an attached file or one in the folder, through `folder.file_of`) and a result name.
  pandoc writes to a temporary folder; the user then picks the place. Off by default (`ChatTools.convert`).
- pandoc is not bundled (GPL, ~40 MB): the Tools tab installs one pinned release into the data folder. To update it,
  change `VERSION` and all four sizes and SHA-256 sums (`gh release view VERSION -R jgm/pandoc --json assets`), and
  check `pandoc-api-version` in `_literal` against `pandoc -t json`.
- Always `--sandbox` (no reading of other files or URLs from a document), with a heap limit and a timeout.
- `.txt` and formats pandoc cannot open go in as a JSON document built from their lines (`_literal`), so nothing in
  them is read as markup.
- Checked with real pandoc 3.15 on Linux and end to end with LFM3-1.7B (CPU). The macOS and Windows downloads have
  not been run.

## Web pages and downloads

- **The model never picks an address freely** (`web.Allowed`): search results (kept in a reply's `meta["sources"]`)
  and URLs typed by the user. What gets requested is the stored URL, not the model's spelling. Links found on an
  opened page may be downloaded (confirmed every time) but not opened: otherwise a page could steer what is sent.
- `web.check_url` blocks non-public addresses, on every redirect too. It resolves the name and httpx resolves it
  again, so DNS rebinding is not covered.
- Both are off by default. A download goes to the path the user picks and is never opened.
- Checked end to end on LFM3-1.7B (CPU) with Wikipedia, GitHub and example.com.

## Images in the chat

- Attaching, pasting and dropping pictures works only when the selected model has a vision encoder
  (`layout.supports_images`: `openvino_vision_embeddings_model.xml` next to the language model). `/health` reports
  `images` as well.
- The request uses the OpenAI format: `content` is a list with a `text` part and `image_url` parts holding
  `data:image/...;base64` URIs. The server (`image_uris`, `decode_image`) takes them from the last user message only
  and passes them to `VLMPipeline.generate(history, images=...)`; remote URLs are never fetched. The tensor is NHWC
  with a batch of one, and it comes from `openvino.Tensor` (not `openvino_genai`).
- Two settings: `image_copy` (default on: our copy in the data folder, so the history survives deleting the original;
  off: only the path) and `image_downscale` (default on: longer side at most `attachments.MAX_SIDE`; a big picture
  is thousands of tokens, and a single big prefill is risky on an iGPU). Deleting a session deletes our copies, never
  an original.
- Checked by hand on Qwen3.5-4B-int4 (CPU), downscaled and original size; there is no automated model test, the CI
  machines cannot run one. Thumbnails in the transcript live in the cache folder and can be deleted any time.

## Tools and permissions

- **Two places, do not mix them.** Setting a tool up (an API key, later an installation) is global: the Tools tab
  (`ui/pages/tools.py`) and `Settings`. What the model may use is per chat: the tools menu, stored as
  `chat/tools.ChatTools` in `sessions.tools`, so it can be changed without leaving the chat.
- A new chat inherits only the search engines and opening pages, from the last used chat (`Settings.enabled_tools`
  and `tool_pages` remember them). Folder, creating documents, converting and downloading always start off; a new permission
  that reaches the user's files or writes to disk must too.
- A tool that is not set up is greyed out in the menu with a link to the Tools tab, and stays chosen.
- A save or download dialog of an answer uses that chat's folder (`ChatPage.answer_folder`), not the one on screen.

## Web search in the chat

- Two modes, chosen per model. `/health` reports `tools: true` when the model's chat template renders `tools`
  (`server.template_supports_tools`). Then `ChatWorker._run_with_tool` offers one tool per allowed engine
  (`search_wikipedia`, `search_web` for LangSearch) and the model decides whether and where to search (at most
  `MAX_SEARCHES` per answer; results are numbered across searches so the `[n]` citations match the Sources list).
  Without tool support, `ChatWorker._with_search` searches for every message itself (LangSearch if allowed, else
  the first allowed engine) and puts the results in front of the last question. Checked end to end on LFM3-1.7B
  (CPU) with one engine: "Hi" makes no search, a factual question does; both engines at once and other families are untested.
- Permissions: the wrench button right of Send opens the tools menu (`chat/tools.py`). "Web search" offers Don't
  allow / Allow Wikipedia / Allow LangSearch. This is the only place where the GUI sends user text outside the
  machine, and only to the engines allowed in that menu. Keep it that way and keep it visible.
- Wikipedia is the default (no key, official API, article introductions) but covers encyclopedic
  knowledge only; LangSearch (free API key, no card, 5 requests/s) covers the web. Brave was removed because its
  free plan asks for a credit card, DuckDuckGo because its HTML endpoint answers automated traffic with a
  challenge page. LangSearch's daily token allowance resets at 00:00 UTC; a 429 carries the API's own message. Wikimedia blocks generic User-Agents (403/429) and wants a real project URL or contact in it:
  `websearch.PROJECT_CONTACT` holds the repository URL; keep it pointing at the real project.
- A failed search never blocks the reply: the chat answers without results and shows a notice.

## CI, versions and releases

- **Commit messages and PR titles use Conventional Commits** (`feat:`, `fix:`, `docs:`, `feat!:` /
  `BREAKING CHANGE:`). The release version is computed from them by `cdqag/action-semver@v2`
  (needs `fetch-depth: 0`); every other type is a patch bump, `feat` is minor, breaking is major. Non
  conventional commits only produce a warning (the history before the first release has some).
- `build-and-test.yml` tests pull requests and is also called by `release.yml`. Its `matrix` job is the one list of
  platforms, used for the tests and the release binaries (not a `workflow_call` input: `inputs` are empty on pull
  requests). A push to `master` runs
  test → next version → `gh release create` → matrix build (Linux x86-64 and ARM64, macOS ARM64, Windows) → archives uploaded to that
  release. Nothing is committed back, so there is no loop; the version is stamped into
  `chata/_version.py` on the runner only.
- The binary is a PyInstaller **one-folder** build (`packaging/chata.spec`), not one file: the app starts
  its server and downloader as children of itself and one-file would unpack ~400 MB again for each.
- Children of a frozen app are started as `chata --chata-module chata.server ...` (`core/launch.py`). Any new
  child process must go through `launch.command`, and any module started that way must be listed in
  `hiddenimports` (a package such as `chata.server` needs its `__main__` and the modules it imports by name) in the spec, because nothing imports it statically.
- On macOS the spec first repairs the OpenVINO libraries (`packaging/macho.py`): TBB and hwloc have bytes after their
  signature, which makes `install_name_tool` and therefore PyInstaller fail. The pull request checks do not build
  binaries, so a packaging problem only shows in the release run.
- The smoke test in the workflow runs those entry points and a Qt import from the built binary. Keep it
  when changing the spec; a build that merely exists can still fail at start.
- The Windows build is windowed (no console); `launch._restore_std_streams` gives children their stdout
  back so the progress protocol works. It has not been run on a real Windows machine yet.

## Conventions

- Match the surrounding code: naming, comment density, idioms. Comments explain *why*, not *what*.
- Keep logic that can be tested (`estimate`, `hf`, `toolcalls`, `downloader`) free of Qt imports.
- Add or update a test for any behavior change in those modules. GUI code is not unit tested;
  say so explicitly when you changed GUI code without running it.
- Python 3.14 features are fine (`requires-python = ">=3.14"`).
- Dependencies: `uv add` / `uv remove`; commit `uv.lock`. This is a standalone uv project; do not
  nest it inside another uv workspace (uv would add it as a member and rewrite that lock).
- Anything that builds `Settings`, `SessionStore` or `paths.*` in a script or test must point
  `XDG_CONFIG_HOME` / `XDG_DATA_HOME` / `XDG_CACHE_HOME` at a temp dir first; otherwise it writes to the
  real per-user files (a settings save once could have overwritten a real token).
- Secrets: the HF and LangSearch keys are stored in plain JSON with mode 0600. Never log them or pass them on a
  command line; the download child receives it through the `HF_TOKEN` environment variable.
- Platforms: Linux and Windows on Intel x86-64, Apple silicon macOS (14+), ARM64 Linux (glibc 2.39+, because of
  PySide6). Intel Macs and Windows on ARM are refused (`hardware.unsupported_platform`). macOS and ARM64 Linux run
  on the CPU only and have only been checked by unit tests and CI, not on a real machine; on macOS the hidden
  window returns through the Dock (`app.py`), and `platform.processor()` must not be used (it starts `uname`).
  Keep paths via
  `platformdirs` (`core/paths.py`), never hard-code `~/.cache`.

## Testing in sandboxes and CI

- A headless box usually lacks `libGL`, so the Qt GUI cannot start there. Test logic, not widgets.
- The OpenVINO CPU device works without a GPU; a small model such as `LiquidAI/LFM3-1.7B`
  exported with int4 weights is enough for end-to-end server tests
  (`fastapi.testclient.TestClient(build_app(dir, id, "CPU"))`). On a machine with a real iGPU, test
  with `--device GPU` and a captured client request (a logging proxy between the client and the
  server shows exactly what is sent and returned).
- Long prompts are slow on CPU. Always cap `max_tokens` in tests and set a timeout.
- The server logs one line per request and one per completion (time to first token, tok/s) to
  stderr. Use them when diagnosing "the server is silent" reports; tool-using clients send several thousand
  tokens of system prompt and tool definitions per request, so prefill dominates.

## Known gaps

- No audio or video input, although some models take them. Earlier turns' images are not re-sent, so a
  follow-up question about a picture needs it attached again.
- Conversion of non-OpenVINO models (optimum-intel export) is not implemented; only ready
  `OpenVINO/*` and compatible repos can be downloaded.
- Resume after a cancelled download is not verified.
- Packaging: PyInstaller folders only (no installer, no code signing). Windows, macOS and ARM64 Linux are untested on real machines;
  Linux needs `libxcb-cursor0` installed. Builds are ~430 MB because OpenVINO is bundled whole.
- Cold prefill of a ~7k-token prompt takes ~50 s on the Iris Xe with a 2.6B model; only the
  first turn pays it (prefix cache), a smaller tool set in the client helps.
- Server stderr is not shown in the GUI.
- The tray icon on GNOME needs an AppIndicator extension.
