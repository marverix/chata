# Roadmap

Ideas for where Chata could go next. This is a proposal, not a promise: order and scope may change, and none of it is
implemented yet.

The main theme is giving the model **tools**, with your permission, so that it can work with files and the web. A
request such as "turn this file into a Word document" should just work.

## First: find out what small models can handle

So far tool use has only been checked with web search and a single search engine. Before building on it, try a few
models with four or five fake tools and a set of typical requests. The result decides how much freedom a model gets.

## 0. Before the first release

- CI passes on all four platforms.
- Manual testing on Windows and macOS.

## 1. Files, read only

- Attach a single file to the chat (text, PDF, DOCX). Useful even with models that cannot call tools.
- Permission for a folder: list files, search their contents, read them in parts.
- The chat shows what the model has read.

Putting a whole folder into the context is not planned. Local hardware processes long prompts slowly (about 50 s for
7,000 tokens on an Intel Iris Xe), so the model should search first and read only what it needs.

## 2. Creating files

- Save as TXT, Markdown or DOCX; possibly PDF and XLSX later.
- Every save has a preview and a confirmation, and does not overwrite by default.
- Plain DOCX output can use a bundled library such as `python-docx`, without any external program.

## 3. Internet

- Open a page from the search results (Wikipedia search currently returns article introductions only).
- Download a file into a chosen folder, after confirmation.

## 4. Extensions

- Optional add-ons, for example pandoc for more formats.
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
