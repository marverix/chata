import html
import json
import threading
import uuid
from dataclasses import asdict
from pathlib import Path

import httpx
from PySide6.QtCore import QLocale, QPoint, QStandardPaths, QTimer, Qt, QThread, Signal
from PySide6.QtGui import QActionGroup, QImage
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit,
    QPushButton, QSplitter, QVBoxLayout, QWidget, QWidgetAction,
)

from chata.ui import server_manager as sm
from chata.llm import reasoning
from chata.chat import attachments, documents, export, folder, tools, websearch
from chata.chat.sessions import SessionStore
from chata.core.settings import Settings
from chata.models import downloader, layout
from chata.ui import markdown
from chata.ui.kit import icons, theme
from chata.ui.kit.attachment_bar import AttachmentBar
from chata.ui.kit.removable_list import RemovableList
from chata.ui.kit.transcript import ModelMessage, Transcript, UserMessage


MAX_SEARCHES = 3  # per answer, when the model calls the search tool itself
FONT_SIZES = (14, 16, 18, 20, 24)  # pixels


def _text(content) -> str:
    """The text of a message whose content is a string or a list of OpenAI content parts (text, images)."""
    if isinstance(content, str):
        return content
    return "".join(p.get("text", "") for p in content if p.get("type") == "text")


def _with_text(content, text: str):
    """The same message content with its text replaced; the images stay."""
    if isinstance(content, str):
        return text
    return [{"type": "text", "text": text}, *(p for p in content if p.get("type") != "text")]


class Approval:
    """The user's answer to "may this be sent?", awaited by the worker thread."""

    def __init__(self):
        self.allowed = False
        self.answered = threading.Event()


class SaveRequest:
    """A document shown to the user; the worker thread waits for what they did with it."""

    def __init__(self, proposal: export.Proposal):
        self.proposal = proposal
        self.path = ""  # where it was saved
        self.error = ""  # why saving failed; with neither, the user did not want it
        self.answered = threading.Event()


class ChatWorker(QThread):
    token = Signal(str)
    thought = Signal(str)  # a piece of the model's reasoning
    failed = Signal(str)
    truncated = Signal(str)  # the reply ended early: "length" (token limit) or "repetition" (model looped)
    search_started = Signal(str, str)  # engine, query
    search_done = Signal(int, str)  # number of results, or why it failed
    sources = Signal(object)  # list[websearch.Result] actually given to the model
    approval_needed = Signal(str, str, object)  # engine, query, Approval
    search_declined = Signal(str, str)  # engine, query
    folder_started = Signal(object)  # the trace entry: {"tool", "path", "query", "part"}
    folder_done = Signal(str)  # why it failed, or ""
    tools_unusable = Signal()  # file tools are allowed but the model cannot call tools
    save_needed = Signal(object)  # SaveRequest
    saved = Signal(object)  # the trace entry of a proposed document

    def __init__(self, base_url: str, model: str, messages: list[dict], question: str,
                 search: dict | None = None, guarded: bool = False, root: str = "", can_save: bool = False,
                 attached: list[dict] | None = None, parent=None):
        """`question` is what the user typed, without attached files. `guarded`: the chat holds files, so
        nothing goes to a search engine before the user has seen it and agreed. `root`: the folder the model
        may read. `can_save`: it may propose documents, also as copies of the `attached` files."""
        super().__init__(parent)
        self.base_url, self.model, self.messages, self.search = base_url, model, messages, search
        self.question, self.guarded, self.root = question, guarded, root
        self.can_save, self.attached = can_save, {f["name"]: f for f in attached or []}
        self.saves = 0
        self.declined = False

    def run(self) -> None:
        try:
            if (self.search or self.root or self.can_save) and self._model_calls_tools():
                self._run_with_tool()
                return
            if self.root or self.can_save:
                self.tools_unusable.emit()
            self._stream(self._with_search() if self.search else self.messages)
        except (httpx.HTTPError, ValueError) as e:
            self.failed.emit(str(e))

    def _model_calls_tools(self) -> bool:
        """Does the server's model have a chat template for tools? Then it decides itself when to search."""
        try:
            r = httpx.get(self.base_url.removesuffix("/v1") + "/health", timeout=5)
            return bool(r.json().get("tools"))
        except (httpx.HTTPError, ValueError):
            return False

    def _stream(self, messages: list[dict], tools: list[dict] | None = None) -> tuple[str, list[dict]] | None:
        """One streamed completion. Returns (the text written, the tool calls made), or None after a failure."""
        body = {"model": self.model, "messages": messages, "stream": True}  # the server applies its own, larger limit
        if tools:
            body["tools"] = tools
        text, calls = "", {}
        with httpx.stream("POST", f"{self.base_url}/chat/completions", json=body, timeout=None) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line.startswith("data: ") or line.endswith("[DONE]"):
                    continue
                event = json.loads(line[6:])
                if "error" in event:
                    self.failed.emit(event["error"].get("message", "error"))
                    return None
                choice = event["choices"][0]
                if choice.get("finish_reason") == "length":
                    self.truncated.emit(choice.get("chata_stop") or "length")
                delta = choice["delta"]
                if delta.get("reasoning_content"):
                    self.thought.emit(delta["reasoning_content"])
                if delta.get("content"):
                    text += delta["content"]
                    self.token.emit(delta["content"])
                for call in delta.get("tool_calls") or []:  # the server sends each call whole
                    calls[call["index"]] = {k: v for k, v in call.items() if k != "index"}
        return text, [calls[i] for i in sorted(calls)]

    def _may_search(self, engine: str, query: str) -> bool:
        """A file can carry instructions that make the model put its content into a query, so ask first.
        One refusal covers the rest of the answer."""
        if not self.guarded:
            return True
        if not self.declined:
            approval = Approval()
            self.approval_needed.emit(engine, query, approval)
            approval.answered.wait()
            self.declined = not approval.allowed
        if self.declined:
            self.search_declined.emit(engine, query)
        return not self.declined

    def _run_with_tool(self) -> None:
        """The model may call the tools it was allowed (a few times at most); we run them and hand the results
        back."""
        messages = list(self.messages)
        found: list[websearch.Result] = []  # every result so far; the [n] numbers refer to this list
        searches = steps = read = 0
        engines = self.search["engines"] if self.search else []
        while True:
            offered = [websearch.tool(e) for e in engines] if searches < MAX_SEARCHES else []
            if self.root and steps < folder.MAX_STEPS and read < folder.MAX_ANSWER_CHARS:
                offered += folder.definitions()
            if self.can_save and self.saves < export.MAX_SAVES:
                offered.append(export.definition())
            done = self._stream(messages, offered or None)  # without tools it has to answer
            if done is None:
                return
            text, calls = done
            names = {t["function"]["name"] for t in offered}
            calls = [c for c in calls if c["function"]["name"] in names]
            if not calls:
                return
            messages.append({"role": "assistant", "content": text, "tool_calls": calls})
            for call in calls:
                name, raw = call["function"]["name"], call["function"]["arguments"]
                if name == export.SAVE:
                    content = self._save(export.arguments(raw))
                elif name in folder.NAMES:
                    steps += 1
                    if steps > folder.MAX_STEPS or read >= folder.MAX_ANSWER_CHARS:
                        content = "No more files can be opened for this answer. Answer with what you have."
                    else:
                        content = self._use_folder(name, folder.arguments(raw))
                        read += len(content)
                else:
                    searches += 1
                    content = self._search(websearch.engine_for_tool(name), raw, found)
                    if self.declined:
                        searches = MAX_SEARCHES  # no more offers
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": content})

    def _use_folder(self, name: str, args: dict) -> str:
        self.folder_started.emit({"tool": name, **args})
        content, error = folder.run(self.root, name, args)
        if self.can_save and name == folder.READ and not error:
            content += export.copy_hint(args["path"])
        self.guarded = True  # from here on the model knows what is in the folder
        self.folder_done.emit(error)
        return content

    def _save(self, args: dict) -> str:
        """Have the user look at the proposed document; returns what the model is told."""
        self.saves += 1
        try:
            proposal = self._proposal(args)
        except folder.FolderError as e:
            self.saved.emit({"tool": export.SAVE, "path": export.safe_name(args["filename"]), "error": str(e)})
            return f"Nothing was saved: {e}"
        request = SaveRequest(proposal)
        self.save_needed.emit(request)
        request.answered.wait()
        entry = {"tool": export.SAVE, "path": request.path or proposal.name, "error": request.error,
                 "declined": not request.path and not request.error}
        self.saved.emit(entry)
        if request.path:
            return f"The user saved the document as {Path(request.path).name}. Do not repeat its content."
        self.saves = export.MAX_SAVES  # no more offers
        return f"Saving failed: {request.error}" if request.error else "The user chose not to save the document."

    def _proposal(self, args: dict) -> export.Proposal:
        """The document the model asked for. A copy takes the file's own text, not the model's retelling."""
        name, source = export.safe_name(args["filename"]), args["copy_of"]
        if not source:
            if not args["content"]:
                raise folder.FolderError("Give either content or copy_of.")
            return export.Proposal(name, args["content"], markdown=True)
        attached = self.attached.get(source) or self.attached.get(Path(source).name)
        if attached:
            text, cut = attached["text"], attached.get("truncated", False)
        elif self.root:
            text, cut = folder.text_of(self.root, source)
            self.guarded = True
        else:
            raise folder.FolderError(f"There is no file called {source}.")
        if cut:
            raise folder.FolderError("Only the beginning of that file is available, so it cannot be copied whole.")
        return export.Proposal(name, text, markdown=source.lower().endswith(".md"), source=source)

    def _search(self, engine: str, raw_arguments, found: list) -> str:
        query = websearch.tool_query(raw_arguments) or self.question[:200]
        if not self._may_search(engine, query):
            return ("The user saw the query and refused this search. Say that the search was not allowed, "
                    "and answer from what you already know.")
        self.search_started.emit(engine, query)
        try:
            results = websearch.search(query, engine, self.search["api_key"], lang=self.search["lang"])
        except websearch.SearchError as e:
            self.search_done.emit(0, str(e))
            return f"The web search failed: {e}"
        numbered = []
        for r in results:
            if r not in found:
                found.append(r)
            numbered.append((found.index(r) + 1, r))
        self.sources.emit(list(found))
        self.search_done.emit(len(results), "")
        return websearch.tool_result(numbered)

    def _with_search(self) -> list[dict]:
        """The history with web results put in front of the last question; unchanged if search fails."""
        engine, query = self._forced_engine(), self._query(self.question)
        if not self._may_search(engine, query):
            return self.messages
        self.search_started.emit(engine, query)
        try:
            results = websearch.search(query, engine, self.search["api_key"], lang=self.search["lang"])
        except websearch.SearchError as e:
            self.search_done.emit(0, str(e))
            return self.messages
        self.search_done.emit(len(results), "")
        if not results:
            return self.messages
        self.sources.emit(results)
        last = {"role": "user", "content": _with_text(
            self.messages[-1]["content"],
            websearch.context_prompt(_text(self.messages[-1]["content"]), query, results))}
        return [*self.messages[:-1], last]

    def _forced_engine(self) -> str:
        """Without tool support one engine searches for every message: the broader one if it was allowed."""
        engines = self.search["engines"]
        return websearch.LANGSEARCH if websearch.LANGSEARCH in engines else engines[0]

    def _query(self, question: str) -> str:
        """The question itself for the first message; a model-written standalone query for follow-ups."""
        if sum(m["role"] == "user" for m in self.messages) < 2:
            return question[:200]
        ask = [*self.messages[-7:-1], {"role": "user", "content": (
            f"{question}\n\nWrite one short web search query (at most 8 words) that finds the answer to "
            "the message above, in the context of this conversation. Reply with the query only.")}]
        body = {"model": self.model, "messages": ask, "max_tokens": 256, "temperature": 0}  # room for reasoning before the query
        try:
            r = httpx.post(f"{self.base_url}/chat/completions", json=body, timeout=60)
            r.raise_for_status()
            return websearch.clean_query(r.json()["choices"][0]["message"]["content"] or "", question)
        except (httpx.HTTPError, ValueError, KeyError):
            return question[:200]


class InputBox(QPlainTextEdit):
    """Enter sends, Shift+Enter inserts a newline."""

    submitted = Signal()
    files_received = Signal(list)  # paths of files that were pasted or dropped
    accepts_images = False  # the page switches this on while the model can look at pictures

    def canInsertFromMimeData(self, source) -> bool:
        return (bool(self._files(source)) or (self.accepts_images and source.hasImage())
                or super().canInsertFromMimeData(source))

    def insertFromMimeData(self, source) -> None:
        found = self._files(source)
        if not found and self.accepts_images and source.hasImage():  # a screenshot or a picture from a browser
            image = source.imageData()
            if isinstance(image, QImage) and not image.isNull():
                path = attachments.folder() / f"{uuid.uuid4().hex}.png"
                image.save(str(path))
                found = [str(path)]
        if found:
            self.files_received.emit(found)
            return
        super().insertFromMimeData(source)

    @staticmethod
    def _files(source) -> list[str]:
        return [u.toLocalFile() for u in source.urls() if u.isLocalFile() and Path(u.toLocalFile()).is_file()]

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.submitted.emit()
            return
        super().keyPressEvent(e)


class ChatPage(QWidget):
    badge_changed = Signal(str)  # "busy": an answer is being written, "new": one waits to be read, "": neither

    # An answer ended while the window was not focused: (session id, its title, whether it went well).
    answered_away = Signal(int, str, bool)

    def __init__(self, manager: sm.ServerManager, store: SessionStore, start_server, settings: Settings):
        super().__init__()
        self.manager, self.store, self.start_server, self.settings = manager, store, start_server, settings
        self.session_id: int | None = None
        self.worker: ChatWorker | None = None
        self.answering: int | None = None  # the session the worker writes to
        self.unread: set[int] = set()  # sessions with an answer the user has not seen
        self.badge = ""
        self.reply = ""
        self.thinking = ""
        self.expanded: set[str] = set()  # transcript keys of reasoning blocks the user opened
        self.error = ""
        self.notice = ""
        self.searching = False
        self.trace: list[dict] = []  # the tools the reply being written has used
        self.model = ""  # who is writing it
        self.found: list = []
        self.live: ModelMessage | None = None  # its bubble, while its chat is on screen

        self.banner = QFrame()
        self.banner.setObjectName("Banner")
        brow = QHBoxLayout(self.banner)
        self.banner_label = QLabel(self.tr("The server is not running."))
        self.banner_btn = QPushButton(self.tr("Start server"))
        self.banner_btn.clicked.connect(start_server)
        theme.set_tone(self.banner_btn, "go")
        self.banner_btn.setIcon(icons.icon("play", theme.BG))
        brow.addWidget(self.banner_label, 1)
        brow.addWidget(self.banner_btn)

        self.sessions = RemovableList()
        self.sessions.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sessions.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.sessions.currentItemChanged.connect(self._session_picked)
        new_btn = QPushButton(self.tr("New chat"))
        new_btn.setIcon(icons.icon("plus", theme.INK))
        new_btn.clicked.connect(self.new_session)
        self.sessions.remove_requested.connect(self._delete_clicked)
        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(new_btn)
        sl.addWidget(self.sessions, 1)

        self.transcript = Transcript()
        self.font_btn = QPushButton()
        self.font_btn.setObjectName("IconBtn")
        self.font_btn.setIcon(icons.icon("text_size", theme.INK))
        self.font_btn.setToolTip(self.tr("Text size"))
        self.font_btn.setAccessibleName(self.tr("Text size"))
        self.font_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.font_btn.clicked.connect(self._open_font_sizes)
        self.tools_btn = QPushButton()
        self.tools_btn.setObjectName("IconBtn")
        self.tools_btn.setIcon(icons.icon("tools", theme.INK))
        self.tools_btn.setProperty("composer", True)
        self.tools_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tools_btn.clicked.connect(self._open_tools)
        self.input = InputBox(placeholderText=self.tr("Message (Enter sends, Shift+Enter adds a line)"))
        self.input.setFixedHeight(46)
        self.input.setProperty("composer", True)  # one height for the whole bottom row, see theme.py
        self.input.submitted.connect(self.send)
        self.input.files_received.connect(self._add_files)
        self.attach_btn = QPushButton()
        self.attach_btn.setObjectName("IconBtn")
        self.attach_btn.setIcon(icons.icon("clip", theme.INK))
        self.attach_btn.setToolTip(self.tr("Attach a file"))
        self.attach_btn.setProperty("composer", True)
        self.attach_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.attach_btn.clicked.connect(self._choose_files)
        self.attach_bar = AttachmentBar()
        self.send_btn = QPushButton()
        self.send_btn.setObjectName("SendBtn")
        self.send_btn.setIcon(icons.icon("send", theme.BG))
        self.send_btn.setToolTip(self.tr("Send"))
        self.send_btn.clicked.connect(self.send)
        theme.set_primary(self.send_btn, True)
        irow = QHBoxLayout()
        irow.addWidget(self.input, 1)
        irow.setSpacing(10)
        irow.insertWidget(0, self.attach_btn, 0, Qt.AlignmentFlag.AlignBottom)
        irow.addWidget(self.send_btn, 0, Qt.AlignmentFlag.AlignBottom)
        irow.addWidget(self.tools_btn, 0, Qt.AlignmentFlag.AlignBottom)
        main = QWidget()
        ml = QVBoxLayout(main)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(self.transcript, 1)
        ml.addWidget(self.attach_bar)
        ml.addLayout(irow)

        split = QSplitter()
        split.setHandleWidth(14)  # the gap between the sessions and the conversation; the style sheet's width is ignored
        split.setChildrenCollapsible(False)
        split.addWidget(side)
        split.addWidget(main)
        split.setSizes([200, 700])
        lay = QVBoxLayout(self)
        lay.addWidget(self.banner)
        lay.addWidget(split, 1)

        manager.state_changed.connect(self._server_changed)
        # The user coming back to the window counts as seeing the answer; asked once Qt has settled the focus.
        QApplication.instance().focusWindowChanged.connect(lambda _: QTimer.singleShot(0, self, self._update_badge))
        self._reload_sessions()
        self._server_changed()
        self._refresh_attach()
        self._refresh_tools()

    # --- sessions -----------------------------------------------------------
    def _reload_sessions(self, select: int | None = None) -> None:
        self.sessions.blockSignals(True)
        self.sessions.clear()
        for s in self.store.sessions():
            item = QListWidgetItem(s.title or self.tr("New chat"))
            item.setData(Qt.ItemDataRole.UserRole, s.id)
            self.sessions.addItem(item)
            if s.id == (select or self.session_id):
                self.sessions.setCurrentItem(item)
        self.sessions.blockSignals(False)

    def new_session(self) -> None:
        self.session_id = self.store.create()
        self._reload_sessions(self.session_id)
        self._render()
        self._update_badge()

    def _delete_clicked(self, item) -> None:
        sid = item.data(Qt.ItemDataRole.UserRole)
        if sid == self.answering:
            return  # its answer is still being written
        answer = QMessageBox.question(
            self, self.tr("Chata"),
            self.tr("Delete the chat \"%1\"? This cannot be undone.").replace("%1", item.text()),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.store.delete(sid)
        self.unread.discard(sid)
        if sid == self.session_id:
            self.session_id = None
        self._reload_sessions()
        self._render()
        self._update_badge()

    def _session_picked(self, item) -> None:
        self.session_id = item.data(Qt.ItemDataRole.UserRole) if item else None
        self._render()
        self._update_badge()

    def open_session(self, sid: int) -> None:
        """Show this chat, if it still exists."""
        for row in range(self.sessions.count()):
            if self.sessions.item(row).data(Qt.ItemDataRole.UserRole) == sid:
                self.sessions.setCurrentRow(row)

    # --- the dot on the chat icon ---------------------------------------------
    def _update_badge(self) -> None:
        window = self.window()
        if self.isVisible() and window.isActiveWindow() and not window.isMinimized():
            self.unread.discard(self.session_id)  # the user is looking at it
        badge = "busy" if self.answering is not None else "new" if self.unread else ""
        if badge != self.badge:
            self.badge = badge
            self.badge_changed.emit(badge)


    def _render(self) -> None:
        """Rebuild the conversation; while a reply is written only its own bubble changes (`_update_live`)."""
        self.transcript.clear()
        self.live = None
        if self.session_id is None:
            return
        size = self.settings.chat_font_size
        for i, m in enumerate(self.store.messages(self.session_id)):
            if m.role == "user":
                pictures = "".join(
                    markdown.picture(attachments.thumbnail(p), self.tr("%1 (file not found)").replace("%1", Path(p).name))
                    for p in m.images)
                names = "<br>".join(self._file_name(f) for f in m.meta.get("files", []))
                files = f'<p style="color: {theme.MUTED};">{names}</p>' if names else ""
                shown = (f"<p>{pictures}</p>" if pictures else "") + files + markdown.plain(m.content)
                self.transcript.add(UserMessage(shown, size, self.tr("You")))
                continue
            thinking, answer = reasoning.split_stored(m.content)
            reply = ModelMessage(m.meta.get("model", ""), size)
            for used in m.meta.get("tools", []):
                reply.add_tool(self._tool_text(used), icon_name=self._tool_icon(used))
            if thinking:
                key = f"{self.session_id}:{i}"
                block = reply.add_thinking(self.tr("Thinking"), key in self.expanded)
                block.text.set_content(markdown.to_html(thinking))
                block.toggled.connect(lambda on, k=key: self._remember_expanded(k, on))
            if answer:
                reply.answer.set_content(markdown.to_html(answer))
                reply.answer.show()
            self.transcript.add(reply)
        if self.answering is not None and self.answering == self.session_id:
            self.live = ModelMessage(self.model, size)
            self.transcript.add(self.live)
            self._update_tools()
            self._update_live()
        for text, color, mark in ((self.notice, theme.MUTED, "ⓘ"), (self.error, theme.BAD, "⚠")):
            if text:
                label = QLabel(f"{mark} {text}")
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setWordWrap(True)
                label.setStyleSheet(f"color: {color}; font-size: {size - 2}px;")
                self.transcript.add(label)

    def _file_name(self, stored: dict) -> str:
        name = stored["name"]
        if stored.get("truncated"):
            name = self.tr("%1 (only the beginning was sent)").replace("%1", name)
        return f"▤ {html.escape(name)}"

    def _update_tools(self) -> None:
        if self.live is None:
            return
        self.live.clear_tools()
        for i, used in enumerate(self.trace):
            running = self.searching and i == len(self.trace) - 1
            self.live.add_tool(self._tool_text(used, running), running, self._tool_icon(used))

    def _update_live(self) -> None:
        live = self.live
        if live is None:
            return
        if self.thinking:
            block = live.thinking
            if block is None:
                block = live.add_thinking(self.tr("Thinking"), "live" in self.expanded)
                block.toggled.connect(lambda on: self._remember_expanded("live", on))
            block.text.set_content(markdown.streaming_html(self.thinking))
        if self.reply:
            live.answer.set_content(markdown.streaming_html(self.reply))
            live.answer.show()
        reasoning_now = bool(self.thinking) and not self.reply and not self.searching
        if live.thinking:
            live.thinking.dots.setVisible(reasoning_now)
        # The dots are always somewhere while the model works: the search line, the reasoning or below the text.
        live.activity.set_text(self.tr("Writing") if self.reply else self.tr("Waiting for the model"))
        live.activity.setVisible(not self.searching and not reasoning_now)

    @staticmethod
    def _tool_icon(used: dict) -> str:
        return "file" if "tool" in used else "globe"

    def _folder_text(self, used: dict, running: bool) -> str:
        match used["tool"]:
            case folder.LIST:
                text = self.tr("Listing files: %1") if running else self.tr("Listed files: %1")
                what = used["path"] or "/"
            case folder.SEARCH:
                text = self.tr("Searching files for \"%1\"") if running else self.tr("Searched files for \"%1\"")
                what = used["query"]
            case export.SAVE:
                if used.get("declined"):
                    return self.tr("You did not save %1").replace("%1", used["path"])
                text = self.tr("Saved %1") if not used.get("error") else self.tr("Not saved: %1")
                what = used["path"]
            case _:
                text = self.tr("Reading %1") if running else self.tr("Read %1")
                what = used["path"]
                if used["part"] > 1:
                    what = self.tr("%1, part %2").replace("%1", what).replace("%2", str(used["part"]))
        text = text.replace("%1", what)
        if used.get("error"):
            return text + " · " + self.tr("failed: %1").replace("%1", used["error"])
        return text

    def _tool_text(self, used: dict, running: bool = False) -> str:
        if "tool" in used:
            return self._folder_text(used, running)
        name = {websearch.WIKIPEDIA: "Wikipedia", websearch.LANGSEARCH: "LangSearch"}.get(used["engine"], used["engine"])
        if running:
            text = self.tr("Searching %1: \"%2\"")
        else:
            text = self.tr("Searched %1: \"%2\"")
        if used.get("declined"):
            text = self.tr("You did not let %1 search for: \"%2\"")
        text = text.replace("%1", name).replace("%2", used["query"])
        if running or used.get("declined"):
            return text
        if used.get("error"):
            return text + " · " + self.tr("failed, answered without it: %1").replace("%1", used["error"])
        return text + " · " + self.tr("results: %1").replace("%1", str(used.get("count", 0)))

    def _remember_expanded(self, key: str, on: bool) -> None:
        if on:
            self.expanded.add(key)
        else:
            self.expanded.discard(key)

    def _open_font_sizes(self) -> None:
        menu = QMenu(self)
        group = QActionGroup(menu)
        names = (self.tr("Small"), self.tr("Medium"), self.tr("Large"), self.tr("Very large"), self.tr("Huge"))
        for name, size in zip(names, FONT_SIZES):
            action = menu.addAction(f"{name} ({size} px)")
            action.setCheckable(True)
            action.setChecked(size == self.settings.chat_font_size)
            action.setData(size)
            group.addAction(action)
        picked = menu.exec(self.font_btn.mapToGlobal(
            QPoint(self.font_btn.width() - menu.sizeHint().width(), self.font_btn.height() + 4)))
        if picked:
            self.settings.chat_font_size = picked.data()
            self.settings.save()
            self._render()

    # --- sending ------------------------------------------------------------
    def _server_changed(self, *_) -> None:
        running = self.manager.state == sm.RUNNING
        self.banner.setVisible(not running)
        self.banner_btn.setEnabled(self.manager.state != sm.STARTING)
        self.banner_label.setText(
            self.tr("The server is starting…") if self.manager.state == sm.STARTING
            else self.tr("The server is not running."))
        self.send_btn.setEnabled(running)
        self.input.setEnabled(running)
        self.attach_btn.setEnabled(running)

    def send(self) -> None:
        text = self.input.toPlainText().strip()
        chosen = self.attach_bar.paths() if self._images_supported() else []
        files = [asdict(d) for d in documents.fit(self.attach_bar.documents())]
        if (not text and not chosen and not files) or self.manager.state != sm.RUNNING or (self.worker and self.worker.isRunning()):
            return
        text = text or (self.tr("Summarize this file.") if files else self.tr("Describe this image."))
        if self.session_id is None:
            self.session_id = self.store.create()
        try:  # read the pictures first: a broken file should stop the send, not leave half a message
            image_parts = [{"type": "image_url", "image_url": {"url": attachments.encode(p, self.settings.image_downscale)}}
                           for p in chosen]
            stored = [attachments.store(p, self.settings.image_copy) for p in chosen]
        except (OSError, ValueError) as e:
            self.error = self.tr("Could not read the image: %1").replace("%1", str(e))
            self._render()
            return
        self.attach_bar.clear()
        if not self.store.messages(self.session_id):
            self.store.set_title(self.session_id, text.splitlines()[0][:40])
        self.store.add(self.session_id, "user", text, stored, {"files": files} if files else None)
        self.input.clear()
        self.reply = self.thinking = self.error = self.notice = ""
        self.searching, self.trace, self.found = False, [], []
        self.model = self.manager.model_id
        # The model gets its earlier answers without their reasoning.
        messages = self.store.messages(self.session_id)
        history = []
        for m in messages:
            content = m.content
            if m.role == "assistant":
                content = reasoning.split_stored(content)[1]
            elif m.meta.get("files"):  # unlike pictures, files go with every later request: follow-ups need them
                content = documents.prompt(content, m.meta["files"])
            history.append({"role": m.role, "content": content})
        guarded = any(m.meta.get("files") or any(t.get("tool") in folder.NAMES for t in m.meta.get("tools", []))
                      for m in messages)
        attached = [f for m in messages for f in m.meta.get("files", [])]
        history = [m for m in history if m["content"]]  # a failed reply keeps only the trace of its tools
        if image_parts:  # only the message being answered carries its pictures
            history[-1]["content"] = [{"type": "text", "text": history[-1]["content"]}, *image_parts]
        sid = self.session_id
        engines = self._refresh_tools()
        search = ({"engines": engines, "api_key": self.settings.langsearch_api_key,
                   "lang": (self.settings.language or QLocale().name())[:2].lower() or "en"}
                  if engines else None)
        self.worker = ChatWorker(self.manager.base_url, self.manager.model_id, history, text, search, guarded,
                                 self.settings.tool_folder, self.settings.tool_save, attached, self)
        self.worker.save_needed.connect(self._ask_save)
        self.worker.saved.connect(self._on_saved)
        self.worker.folder_started.connect(self._on_folder_started)
        self.worker.folder_done.connect(self._on_folder_done)
        self.worker.tools_unusable.connect(self._on_tools_unusable)
        self.worker.approval_needed.connect(self._ask_approval)
        self.worker.search_declined.connect(self._on_search_declined)
        self.worker.search_started.connect(self._on_search_started)
        self.worker.search_done.connect(self._on_search_done)
        self.worker.sources.connect(self._on_sources)
        self.worker.truncated.connect(self._on_truncated)
        self.worker.token.connect(self._on_token)
        self.worker.thought.connect(self._on_thought)
        self.worker.failed.connect(lambda err: self._on_failed(sid, err))
        self.worker.finished.connect(lambda: self._on_finished(sid))
        self.send_btn.setEnabled(False)
        self.answering = sid
        self.unread.discard(sid)
        self.worker.start()
        self._update_badge()
        self._reload_sessions(sid)
        self._render()
        self.transcript.follow()

    # --- attachments ------------------------------------------------------------
    def _images_supported(self) -> bool:
        repo = self.settings.active_model
        return bool(repo) and layout.supports_images(downloader.local_dir(repo))

    def _refresh_attach(self) -> None:
        """Pictures only for a model with a vision encoder; documents are text, any model takes them."""
        ok = self._images_supported()
        self.input.accepts_images = ok
        if not ok:
            self.attach_bar.clear_images()

    def _choose_files(self) -> None:
        kinds = ("*.txt *.md *.adoc *.tex *.rst *.csv *.tsv *.json *.xml *.yaml *.yml *.html *.log "
                 "*.pdf *.rtf *.docx *.xlsx *.pptx *.odt *.ods *.odp")
        if self._images_supported():
            kinds += " " + " ".join(f"*{e}" for e in attachments.EXTENSIONS)
        filters = (self.tr("Documents and images (%1)") if self._images_supported()
                   else self.tr("Documents (%1)")).replace("%1", kinds)
        files, _ = QFileDialog.getOpenFileNames(
            self, self.tr("Attach a file"), "", f"{filters};;{self.tr('All files (*)')}")
        self._add_files(files)

    def _add_files(self, files: list[str]) -> None:
        pictures = [f for f in files if attachments.is_image(f)]
        problems = []
        if pictures and not self._images_supported():
            problems.append(self.tr("The selected model cannot look at images."))
        elif pictures:
            room = attachments.MAX_IMAGES - len(self.attach_bar.paths())
            self.attach_bar.add(pictures)
            if len(pictures) > room:
                problems.append(self.tr("You can attach up to %1 images to a message.")
                                .replace("%1", str(attachments.MAX_IMAGES)))
        for path in (f for f in files if not attachments.is_image(f)):
            if len(self.attach_bar.documents()) >= documents.MAX_FILES:
                problems.append(self.tr("You can attach up to %1 files to a message.")
                                .replace("%1", str(documents.MAX_FILES)))
                break
            try:
                self.attach_bar.add_document(path, documents.read(path))
            except documents.DocumentError as e:
                problems.append(f"{Path(path).name}: {self._document_problem(e.reason)}")
        if problems:
            box = QMessageBox(QMessageBox.Icon.Warning, self.tr("Chata"), "\n".join(problems), parent=self)
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.exec()

    def _document_problem(self, reason: str) -> str:
        match reason:
            case documents.TOO_BIG:
                return self.tr("the file is too large.")
            case documents.NOT_TEXT:
                return self.tr("only text, PDF, RTF, Office and OpenDocument files can be read.")
            case documents.ENCRYPTED:
                return self.tr("the PDF is protected with a password.")
            case documents.NO_TEXT:
                return self.tr("there is no text in it (a scanned document?).")
            case _:
                return self.tr("the file is damaged or cannot be opened.")

    def _ask_approval(self, engine: str, query: str, approval: Approval) -> None:
        try:
            name = {websearch.WIKIPEDIA: "Wikipedia", websearch.LANGSEARCH: "LangSearch"}.get(engine, engine)
            title = next((s.title for s in self.store.sessions() if s.id == self.answering), "")
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle(self.tr("Chata"))
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText(self.tr("In the chat \"%1\" the model wants to send this to %2:").replace("%2", name)
                        .replace("%1", title) + f"\n\n{query}")
            box.setInformativeText(self.tr(
                "The model has read files in this chat. Check that the query holds nothing from them that should stay "
                "on this computer."))
            send = box.addButton(self.tr("Send"), QMessageBox.ButtonRole.AcceptRole)
            box.setDefaultButton(box.addButton(self.tr("Don't send"), QMessageBox.ButtonRole.RejectRole))
            QApplication.alert(self.window())
            box.exec()
            approval.allowed = box.clickedButton() is send
        finally:
            approval.answered.set()  # the worker waits for this, whatever happened here

    def _on_search_declined(self, engine: str, query: str) -> None:
        self.trace.append({"engine": engine, "query": query, "declined": True})
        self._update_tools()
        self._update_live()

    # --- tools the model may use ----------------------------------------------
    def _refresh_tools(self) -> list[str]:
        """Drop permissions that cannot be used (LangSearch lost its key), show the state on the button, and
        return what the model may use now."""
        st = self.settings
        allowed = tools.allowed(st.enabled_tools, st.langsearch_api_key)
        gone = bool(st.tool_folder) and not Path(st.tool_folder).is_dir()
        if allowed != st.enabled_tools or gone:
            st.enabled_tools = allowed
            st.tool_folder = "" if gone else st.tool_folder
            st.save()
        names = {p.id: p.name for p in tools.PERMISSIONS}
        shown = [names[i] for i in allowed]
        if st.tool_folder:
            shown.append(self.tr("reading %1").replace("%1", st.tool_folder))
        if st.tool_save:
            shown.append(self.tr("creating documents"))
        theme.set_flag(self.tools_btn, "on", bool(shown))
        self.tools_btn.setToolTip(
            self.tr("Tools: allowed for the model: %1").replace("%1", ", ".join(shown))
            if shown else self.tr("Tools: none allowed for the model"))
        return allowed

    def _open_tools(self) -> None:
        """A menu that stays open while the user ticks permissions. What the model searches for is sent to the
        engines allowed here, and to no other place."""
        st = self.settings
        self._refresh_tools()
        menu = QMenu(self)
        menu.setMinimumWidth(300)

        def row(widget: QWidget) -> None:
            action = QWidgetAction(menu)
            action.setDefaultWidget(widget)
            menu.addAction(action)

        title = QLabel(self.tr("Web search"))
        title.setObjectName("MenuTitle")
        row(title)
        none = QCheckBox(self.tr("Don't allow"))
        row(none)
        boxes: dict[str, QCheckBox] = {}
        for perm in tools.PERMISSIONS:
            usable = tools.available(perm.id, st.langsearch_api_key)
            label = self.tr("Allow %1").replace("%1", perm.name)
            if not usable:
                label = self.tr("%1 (add an API key in Settings)").replace("%1", label)
            boxes[perm.id] = QCheckBox(label)
            boxes[perm.id].setEnabled(usable)
            row(boxes[perm.id])
        title = QLabel(self.tr("Files on this computer"))
        title.setObjectName("MenuTitle")
        row(title)
        no_folder = QCheckBox(self.tr("Don't allow"))
        row(no_folder)
        reading = QCheckBox()
        row(reading)
        if st.tool_folder:  # ticking it off is the same as "Don't allow"; another folder has its own line
            another = QPushButton(self.tr("Choose another folder…"))
            another.setObjectName("MenuLink")
            another.setCursor(Qt.CursorShape.PointingHandCursor)
            row(another)
            another.clicked.connect(lambda: (menu.close(), self._choose_folder()))
        saving = QCheckBox(self.tr("Allow creating documents (asks every time)"))
        row(saving)
        for box in (none, *boxes.values(), no_folder, reading, saving):
            box.setObjectName("MenuCheck")

        def sync() -> None:
            no_folder.setChecked(not st.tool_folder and not st.tool_save)
            saving.setChecked(st.tool_save)
            reading.setChecked(bool(st.tool_folder))
            name = Path(st.tool_folder).name or st.tool_folder
            reading.setText(self.tr("Allow reading \"%1\"").replace("%1", name) if st.tool_folder
                            else self.tr("Allow reading a folder…"))
            none.setChecked(not st.enabled_tools)
            for tool_id, box in boxes.items():
                box.setChecked(tool_id in st.enabled_tools)

        def changed(tool_id: str | None, on: bool) -> None:
            if tool_id is None:  # "Don't allow" clears the rest
                st.enabled_tools = []
            elif on:
                st.enabled_tools = [*st.enabled_tools, tool_id]
            else:
                st.enabled_tools = [t for t in st.enabled_tools if t != tool_id]
            st.save()
            self._refresh_tools()
            sync()

        def forbid_files() -> None:
            st.tool_folder, st.tool_save = "", False
            st.save()
            self._refresh_tools()
            sync()

        def reading_clicked(on: bool) -> None:
            if on:
                menu.close()
                self._choose_folder()
            else:
                st.tool_folder = ""
                st.save()
                self._refresh_tools()
                sync()

        def saving_clicked(on: bool) -> None:
            st.tool_save = on
            st.save()
            self._refresh_tools()
            sync()

        saving.clicked.connect(saving_clicked)
        no_folder.clicked.connect(forbid_files)
        reading.clicked.connect(reading_clicked)
        none.clicked.connect(lambda: changed(None, True))
        for tool_id, box in boxes.items():
            box.clicked.connect(lambda on, t=tool_id: changed(t, on))
        sync()
        menu.adjustSize()
        size = menu.sizeHint()
        menu.exec(self.tools_btn.mapToGlobal(QPoint(self.tools_btn.width() - size.width(), -size.height() - 6)))

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, self.tr("Folder the model may read"),
                                                  self.settings.tool_folder)
        if chosen:
            self.settings.tool_folder = str(Path(chosen).resolve())
            self.settings.save()
        self._refresh_tools()

    def showEvent(self, event) -> None:  # the key or the selected model may have changed meanwhile
        self._refresh_tools()
        self._refresh_attach()
        super().showEvent(event)
        self._update_badge()

    def _on_search_started(self, engine: str, query: str) -> None:
        self.searching = True
        self.trace.append({"engine": engine, "query": query, "count": 0, "error": ""})
        self._update_tools()
        self._update_live()

    def _on_search_done(self, count: int, error: str) -> None:
        self.searching = False
        self.trace[-1].update(count=count, error=error)
        self._update_tools()
        self._update_live()

    def _on_folder_started(self, used: dict) -> None:
        self.searching = True
        self.trace.append(used)
        self._update_tools()
        self._update_live()

    def _on_folder_done(self, error: str) -> None:
        self.searching = False
        self.trace[-1]["error"] = error
        self._update_tools()
        self._update_live()

    def _on_tools_unusable(self) -> None:
        self.notice = self.tr("This model cannot use tools, so it cannot open the folder or save documents. "
                              "Attach files to the message instead.")
        self._render()

    def _on_saved(self, used: dict) -> None:
        self.trace.append(used)
        self._update_tools()
        self._update_live()

    def _ask_save(self, request: SaveRequest) -> None:
        try:
            if self._confirm_save(request.proposal):
                self._save_as(request)
        finally:
            request.answered.set()  # the worker waits for this, whatever happened here

    def _confirm_save(self, proposal: export.Proposal) -> bool:
        """Show the document before anything touches the disk."""
        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr("Chata"))
        title = next((s.title for s in self.store.sessions() if s.id == self.answering), "")
        label = QLabel(self.tr("In the chat \"%1\" the model made a document: %2").replace("%2", proposal.name)
                       .replace("%1", title))
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        origin = QLabel(
            self.tr("Text copied unchanged from %1.").replace("%1", proposal.source) if proposal.source
            else self.tr("Text written by the model. Check it: if it was meant to copy a file, it may differ."))
        origin.setTextFormat(Qt.TextFormat.PlainText)
        origin.setWordWrap(True)
        origin.setStyleSheet(f"color: {theme.MUTED};")
        preview = QPlainTextEdit()
        preview.setPlainText(proposal.content)
        preview.setReadOnly(True)
        buttons = QDialogButtonBox()
        buttons.addButton(self.tr("Save…"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.tr("Don't save"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout_ = QVBoxLayout(dialog)
        layout_.addWidget(label)
        layout_.addWidget(origin)
        layout_.addWidget(preview, 1)
        layout_.addWidget(buttons)
        dialog.resize(560, 460)
        QApplication.alert(self.window())
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _save_as(self, request: SaveRequest) -> None:
        proposal = request.proposal
        start = self.settings.tool_folder or QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation)
        suffix = Path(proposal.name).suffix
        chosen, _ = QFileDialog.getSaveFileName(
            self, self.tr("Save the document"), str(export.unused(Path(start) / proposal.name)), f"*{suffix}")
        if not chosen:
            return
        path = Path(chosen)
        if path.suffix.lower() not in export.SUFFIXES:  # the dialog did not ask about this name, so do not overwrite
            path = export.unused(path.with_name(path.name + suffix))
        try:
            export.write(path, proposal)
            request.path = str(path)
        except (OSError, ValueError) as e:
            request.error = str(e)

    def _on_sources(self, results: list) -> None:
        self.found = results

    def _on_truncated(self, reason: str) -> None:
        if reason == "repetition":
            self.notice = self.tr("The model got stuck repeating itself and was stopped. Ask again or rephrase; "
                                  "a larger model may cope better.")
        else:
            self.notice = self.tr("The reply hit the length limit and was cut off. Type \"continue\" to get the rest.")

    def _on_thought(self, text: str) -> None:
        self.thinking += text
        self._update_live()

    def _on_token(self, tok: str) -> None:
        self.reply += tok
        self._update_live()

    def _on_failed(self, sid: int, err: str) -> None:
        self.error = err

    def _on_finished(self, sid: int) -> None:
        if self.reply or self.thinking or self.trace:
            answer = self.reply
            if self.found:
                answer += "\n\n" + websearch.sources_markdown(self.found, self.tr("Sources"))
            meta = {"model": self.model, "tools": self.trace}
            self.store.add(sid, "assistant", reasoning.compose(self.thinking.strip(), answer), meta=meta)
            if "live" in self.expanded:  # keep the block open under its new, stored key
                self.expanded.add(f"{sid}:{len(self.store.messages(sid)) - 1}")
        self.expanded.discard("live")
        self.reply = self.thinking = ""
        self.searching, self.trace, self.found = False, [], []
        self.send_btn.setEnabled(self.manager.state == sm.RUNNING)
        self.answering = None
        if sid == self.session_id:
            self._render()
        self.unread.add(sid)
        self._update_badge()  # drops it again if the user is watching
        window = self.window()
        if not window.isVisible() or window.isMinimized() or not window.isActiveWindow():
            title = next((s.title for s in self.store.sessions() if s.id == sid), "")
            self.answered_away.emit(sid, title, not self.error)
