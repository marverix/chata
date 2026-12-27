# Chat

[Documentation index](README.md)

![Chat window](images/chat.png)

## Conversations

- **New chat** starts one. Chats are saved and named after your first message.
- Point at a chat in the list to see the trash can. Deleting asks for confirmation and cannot be undone. A chat
  whose answer is being written cannot be deleted.
- The model sees the earlier messages of the conversation, without its earlier reasoning.
- Your messages are on the right, the model's on the left, with its logo and name.
- The button above the conversation changes the text size.
- Animated dots show that the model is working: waiting, thinking, searching or writing.
- While a reply is being written the send button becomes **Stop**. What was written so far stays, marked as
  stopped. A running download is cancelled too. Enter never stops a reply.
- A reply that used a tool keeps a line saying what was searched, where, and how it went.

## Converting files

"Turn this file into a Word document" is a job for [pandoc](https://pandoc.org), not for the model: it is exact and
takes seconds, while a model would retype the whole text. Set it up once:

1. Open **Tools → File conversion (pandoc)** and press **Install** (about 40 MB from pandoc's GitHub releases,
   checked against a known checksum).
2. In a chat, click the wrench and tick **Allow converting files (asks every time)**.

Then attach a file, or allow a folder, and ask. Chata tells you what was converted and you choose where to save
the result; nothing is written before that.

- Read: Word, OpenDocument text, RTF, Markdown, HTML, LaTeX, reStructuredText, AsciiDoc, EPUB, Org, Typst,
  Jupyter notebooks, CSV, TSV, Excel and PowerPoint.
- Written: DOCX, ODT, PPTX, EPUB, HTML, Markdown, plain text, RTF, reStructuredText, AsciiDoc and LaTeX.
- Plain text files keep their lines, and nothing in them is read as formatting.
- From PDF, ODS and ODP only the text can be taken, so layout and pictures are lost. Chata says so.
- PDF cannot be written.
- pandoc runs in its sandbox mode: a document cannot make it read other files or fetch anything, so pictures that
  a document only links to are left out.
- It needs a model that can call tools.

## Tools of a chat

What the model may use is chosen per chat, with the wrench next to **Send**: search engines, opening pages,
downloading, reading a folder, creating documents and converting files. Each chat remembers its own choice, so changing it in one
leaves the others alone.

A new chat takes the search engines and **Allow opening web pages** from the one you used last. Downloading, the
folder, creating documents and converting files always start off, because they reach your files or write to the disk.

The **Tools** tab describes every tool and holds what is set up once, such as the LangSearch key.

## Reasoning

Thinking models write their reasoning first. It is collapsed under **Thinking**; click to open it.

## Files

Attach a document with the paperclip next to the message box, or drop it there. Every model can read them.

- Up to four per message:
  - text of any kind: TXT, Markdown, AsciiDoc, LaTeX, CSV, JSON, HTML, source code...
  - PDF and RTF
  - Word, Excel and PowerPoint: DOCX, XLSX, PPTX
  - OpenDocument: ODT, ODS, ODP
- The old binary formats (DOC, XLS, PPT) are not supported; save them in a newer one.
- Spreadsheets give the values as last saved, not the formulas.
- The format is
  recognised from the content when the name does not tell. Text that is not UTF-8 or UTF-16 (older Windows
  files) has its encoding guessed, which can get a few accented letters wrong.
- Only the text is read. Scanned PDFs have none, password-protected ones cannot be opened.
- A message takes about 40,000 characters of files (roughly 10,000 tokens). Longer ones are cut, and the chat
  says that only the beginning was sent.
- The files stay part of the conversation, so you can ask follow-up questions. Their text is saved with the chat
  and removed when you delete it.
- A model that can call tools is first told only the name, type and size of each file, and reads the content when
  your question needs it, part by part. Converting a file therefore does not wait for the model to read it. The
  reply shows which parts it read. Small models sometimes read too little; ask them to read the whole file.
- A model without tool support gets the whole text with every message.
- Reading a long file takes a while before the answer starts, especially on a small GPU or a CPU.
- In a chat with files, every web search asks you first. See [Web search](web-search.md).

## Reading a folder

The model can look into one folder that you choose: list it, search file names and contents, and read files in
parts. It cannot change anything.

1. Click the wrench next to **Send**.
2. Under **Files on this computer** pick **Allow reading a folder…**.

<img src="images/tools-menu.png" alt="The tools menu" width="370">

- Off until you choose a folder. Each chat has its own, and you can change it at any time.
- The model stays inside the folder: `..` and links that lead elsewhere do not work. Hidden files and folders
  (names starting with a dot, such as `.env` or `.ssh`) are invisible to it.
- Each reply keeps a line for every listing, search and file read.
- One answer takes at most 6 such steps and about 30,000 characters.
- It needs a model that can call tools (LFM3 and Qwen3.5 do; small Gemma models often ask instead of looking).
  Otherwise the chat says so.
- After the model has read from the folder, every web search in that chat asks you first.

Choose a folder with only what you want the model to see.

## Creating documents

Ask for a document ("write me a plan and save it as a Word file", "turn notes.txt into a DOCX") and the model can
prepare one. Turn it on with the wrench next to **Send**: **Allow creating documents (asks every time)**.

- You see the text first. Nothing is written until you press **Save…** and choose where in the usual file dialog.
  The model cannot pick the place or write files by itself.
- Formats: Word (DOCX), OpenDocument (ODT), Markdown and plain text.
- The suggested name never points at an existing file.
- A conversion copies the text of an attached file, or of a file in your [folder](#reading-a-folder), unchanged.
  Only the text is carried over: the original layout, fonts and pictures are not. Small models sometimes retype a
  file instead of copying it; the preview says which happened, so check it.
- It needs a model that can call tools.

## Images

With a vision-language model the paperclip takes pictures too, and you can paste them. PNG, JPEG and WebP work,
up to four per message.

![Attaching a picture and a document](images/chat-images.png)

Only the pictures of the message being answered are sent to the model. To ask a follow-up about a picture,
attach it again. Copying and resizing are set in [Settings](configuration.md).

## Long or repetitive answers

An answer is cut off at 8192 tokens, and a model stuck repeating itself is stopped. The chat says so in both cases.

## Knowing when an answer is ready

The chat icon carries a dot:

| Dot | Meaning |
|---|---|
| Blue | An answer is being written |
| Green | An answer is ready and you have not seen it |

![The green dot on the chat icon](images/notification-dot.png)

If the window does not have focus when the answer ends, you also get a system notification. Click it to open
that chat. It shows the chat's title, never the answer.
