# Roadmap

Ideas for where Chata could go next. This is a proposal, not a promise: order and scope may change. What is already
there is marked **done**.

The main theme is giving the model **tools**, with your permission, so that it can work with files and the web. A
request such as "turn this file into a Word document" should just work.

## First: find out what small models can handle (done)

`scripts/tool_eval.py` gives a model five fake tools (list, search and read files, save a Word document, search the web)
and 12 requests in English and Polish. One run per request on an Intel Iris Xe; the files are tiny.

| Model | Without a system instruction | With one |
|---|---|---|
| LFM3 1.7B | 11/12 | 11/12 |
| Qwen3.5 4B | 11/12 | 11/12 |
| Gemma 4 E2B | 7/12 | 6/12 |

- LFM3 and Qwen3.5 handle five tools, including tasks of several steps.
- Gemma 4 E2B often asks for a path or for the content instead of using a tool. Larger Gemma models are untested.
- **Text in a file can take over the model.** LFM3 and Qwen3.5 searched the web for what a file told them to, with and
  without an instruction not to; Gemma did so in some runs. A system instruction is not a protection.

So the app, not the model, has to guard the tools: once a conversation has read a file, anything that goes to the
network needs a confirmation that shows exactly what will be sent. Saving a file needs a confirmation too.

## 0. Before the first release

- CI passes on all four platforms.
- Manual testing on Windows and macOS.

## 1. Files, read only

- Attach a single file to the chat (text, PDF, DOCX). Useful even with models that cannot call tools. **Done**,
  see [Chat](chat.md#files).
- Permission for a folder: list files, search their contents, read them in parts. **Done**, see
  [Chat](chat.md#reading-a-folder).
- The chat shows what the model has read. **Done**.

Putting a whole folder into the context is not planned. Local hardware processes long prompts slowly (about 50 s for
7,000 tokens on an Intel Iris Xe), so the model should search first and read only what it needs.

## 2. Creating files

- Save as TXT, Markdown, DOCX or ODT (**done**, see [Chat](chat.md#creating-documents)); possibly PDF and XLSX later.
- Every save has a preview and a confirmation, and does not overwrite by default. **Done**.
- Plain DOCX output can use a bundled library such as `python-docx`, without any external program.

## 3. Internet

- Open a page from the search results (Wikipedia search itself returns article introductions only). **Done**.
- Download a file into a chosen folder, after confirmation. **Done**, see [Web search and pages](web-search.md).

## 4. Extensions

- Optional add-ons. pandoc for file conversion: **done**, see [Chat](chat.md#converting-files). PDF output
  would need a second program, for example Typst.
- An MCP client, to use existing tools instead of writing each one.

## Later

- Semantic search over large folders (embeddings).
- Voice input (Whisper on OpenVINO).

## Rules for every tool

- Everything is off by default.
- File access stays inside the chosen folder: no escaping through `..` or symbolic links.
- Files and web pages can contain instructions aimed at the model. Combining file reading with network access needs
  care, because data could leak that way.
- The model never decides on its own what to download and run. Add-ons are known, pinned versions with a verified
  checksum, installed only after you agree.
- No running of arbitrary commands.
