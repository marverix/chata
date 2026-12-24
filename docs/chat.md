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
- A reply that used a tool keeps a line saying what was searched, where, and how it went.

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
- Long files take a while to process before the answer starts, especially on a small GPU or a CPU.
- In a chat with files, every web search asks you first. See [Web search](web-search.md).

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
