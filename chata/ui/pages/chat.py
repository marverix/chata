import html
import json
import uuid
from pathlib import Path

import httpx
from PySide6.QtCore import QLocale, QPoint, QTimer, Qt, QThread, Signal
from PySide6.QtGui import QActionGroup, QImage
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit,
    QPushButton, QSplitter, QVBoxLayout, QWidget, QWidgetAction,
)

from chata.ui import server_manager as sm
from chata.llm import reasoning
from chata.chat import attachments, tools, websearch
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


class ChatWorker(QThread):
    token = Signal(str)
    thought = Signal(str)  # a piece of the model's reasoning
    failed = Signal(str)
    truncated = Signal(str)  # the reply ended early: "length" (token limit) or "repetition" (model looped)
    search_started = Signal(str, str)  # engine, query
    search_done = Signal(int, str)  # number of results, or why it failed
    sources = Signal(object)  # list[websearch.Result] actually given to the model

    def __init__(self, base_url: str, model: str, messages: list[dict], search: dict | None = None, parent=None):
        super().__init__(parent)
        self.base_url, self.model, self.messages, self.search = base_url, model, messages, search

    def run(self) -> None:
        try:
            if self.search and self._model_calls_tools():
                self._run_with_tool()
            else:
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

    def _run_with_tool(self) -> None:
        """The model may call the search tools it was allowed (a few times at most); we run them and hand the results back."""
        messages = list(self.messages)
        question = _text(messages[-1]["content"])
        found: list[websearch.Result] = []  # every result so far; the [n] numbers refer to this list
        searches = 0
        while True:
            engines = self.search["engines"]
            offered = [websearch.tool(e) for e in engines] if searches < MAX_SEARCHES else None  # then it has to answer
            done = self._stream(messages, offered)
            if done is None:
                return
            text, calls = done
            calls = [c for c in calls if websearch.engine_for_tool(c["function"]["name"]) in engines]
            if not calls or offered is None:
                return
            messages.append({"role": "assistant", "content": text, "tool_calls": calls})
            for call in calls:
                searches += 1
                engine = websearch.engine_for_tool(call["function"]["name"])
                query = websearch.tool_query(call["function"]["arguments"]) or question[:200]
                self.search_started.emit(engine, query)
                try:
                    results = websearch.search(query, engine, self.search["api_key"], lang=self.search["lang"])
                except websearch.SearchError as e:
                    self.search_done.emit(0, str(e))
                    content = f"The web search failed: {e}"
                else:
                    numbered = []
                    for r in results:
                        if r not in found:
                            found.append(r)
                        numbered.append((found.index(r) + 1, r))
                    self.sources.emit(list(found))
                    self.search_done.emit(len(results), "")
                    content = websearch.tool_result(numbered)
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": content})

    def _with_search(self) -> list[dict]:
        """The history with web results put in front of the last question; unchanged if search fails."""
        question = _text(self.messages[-1]["content"])
        engine, query = self._forced_engine(), self._query(question)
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
            self.messages[-1]["content"], websearch.context_prompt(question, query, results))}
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
    images_received = Signal(list)  # paths of images that were pasted or dropped
    accepts_images = False  # the page switches this on while the model can look at pictures

    def canInsertFromMimeData(self, source) -> bool:
        return (self.accepts_images and (source.hasImage() or bool(self._image_files(source)))) or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source) -> None:
        if self.accepts_images:
            found = self._image_files(source)
            if not found and source.hasImage():  # a screenshot or a picture copied from a browser
                image = source.imageData()
                if isinstance(image, QImage) and not image.isNull():
                    path = attachments.folder() / f"{uuid.uuid4().hex}.png"
                    image.save(str(path))
                    found = [str(path)]
            if found:
                self.images_received.emit(found)
                return
        super().insertFromMimeData(source)

    @staticmethod
    def _image_files(source) -> list[str]:
        return [u.toLocalFile() for u in source.urls() if u.isLocalFile() and attachments.is_image(u.toLocalFile())]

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
        self.input.images_received.connect(self._add_images)
        self.attach_btn = QPushButton()
        self.attach_btn.setObjectName("IconBtn")
        self.attach_btn.setIcon(icons.icon("clip", theme.INK))
        self.attach_btn.setToolTip(self.tr("Attach an image"))
        self.attach_btn.setProperty("composer", True)
        self.attach_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.attach_btn.clicked.connect(self._choose_images)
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
                shown = (f"<p>{pictures}</p>" if pictures else "") + markdown.plain(m.content)
                self.transcript.add(UserMessage(shown, size, self.tr("You")))
                continue
            thinking, answer = reasoning.split_stored(m.content)
            reply = ModelMessage(m.meta.get("model", ""), size)
            for used in m.meta.get("tools", []):
                reply.add_tool(self._tool_text(used))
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

    def _update_tools(self) -> None:
        if self.live is None:
            return
        self.live.clear_tools()
        for i, used in enumerate(self.trace):
            running = self.searching and i == len(self.trace) - 1
            self.live.add_tool(self._tool_text(used, running), running)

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

    def _tool_text(self, used: dict, running: bool = False) -> str:
        name = {websearch.WIKIPEDIA: "Wikipedia", websearch.LANGSEARCH: "LangSearch"}.get(used["engine"], used["engine"])
        if running:
            text = self.tr("Searching %1: \"%2\"")
        else:
            text = self.tr("Searched %1: \"%2\"")
        text = text.replace("%1", name).replace("%2", used["query"])
        if running:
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
        if (not text and not chosen) or self.manager.state != sm.RUNNING or (self.worker and self.worker.isRunning()):
            return
        text = text or self.tr("Describe this image.")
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
        self.store.add(self.session_id, "user", text, stored)
        self.input.clear()
        self.reply = self.thinking = self.error = self.notice = ""
        self.searching, self.trace, self.found = False, [], []
        self.model = self.manager.model_id
        # The model gets its earlier answers without their reasoning.
        history = [{"role": m.role, "content": reasoning.split_stored(m.content)[1] if m.role == "assistant" else m.content}
                   for m in self.store.messages(self.session_id)]
        history = [m for m in history if m["content"]]  # a failed reply keeps only the trace of its tools
        if image_parts:  # only the message being answered carries its pictures
            history[-1]["content"] = [{"type": "text", "text": text}, *image_parts]
        sid = self.session_id
        engines = self._refresh_tools()
        search = ({"engines": engines, "api_key": self.settings.langsearch_api_key,
                   "lang": (self.settings.language or QLocale().name())[:2].lower() or "en"}
                  if engines else None)
        self.worker = ChatWorker(self.manager.base_url, self.manager.model_id, history, search, self)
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

    # --- images ---------------------------------------------------------------
    def _images_supported(self) -> bool:
        repo = self.settings.active_model
        return bool(repo) and layout.supports_images(downloader.local_dir(repo))

    def _refresh_attach(self) -> None:
        """Offer attaching only when the selected model has a vision encoder."""
        ok = self._images_supported()
        self.attach_btn.setVisible(ok)
        self.input.accepts_images = ok
        if not ok:
            self.attach_bar.clear()

    def _choose_images(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, self.tr("Attach an image"), "", self.tr("Images (*.png *.jpg *.jpeg *.webp)"))
        self._add_images(files)

    def _add_images(self, files: list[str]) -> None:
        files = [f for f in files if attachments.is_image(f)]
        room = attachments.MAX_IMAGES - len(self.attach_bar.paths())
        self.attach_bar.add(files)
        if len(files) > room:
            self.notice = self.tr("You can attach up to %1 images to a message.").replace("%1", str(attachments.MAX_IMAGES))
            self._render()

    # --- tools the model may use ----------------------------------------------
    def _refresh_tools(self) -> list[str]:
        """Drop permissions that cannot be used (LangSearch lost its key), show the state on the button, and
        return what the model may use now."""
        st = self.settings
        allowed = tools.allowed(st.enabled_tools, st.langsearch_api_key)
        if allowed != st.enabled_tools:
            st.enabled_tools = allowed
            st.save()
        names = {p.id: p.name for p in tools.PERMISSIONS}
        theme.set_flag(self.tools_btn, "on", bool(allowed))
        self.tools_btn.setToolTip(
            self.tr("Tools: allowed for the model: %1").replace("%1", ", ".join(names[i] for i in allowed))
            if allowed else self.tr("Tools: none allowed for the model"))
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
        for box in (none, *boxes.values()):
            box.setObjectName("MenuCheck")

        def sync() -> None:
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

        none.clicked.connect(lambda: changed(None, True))
        for tool_id, box in boxes.items():
            box.clicked.connect(lambda on, t=tool_id: changed(t, on))
        sync()
        menu.adjustSize()
        size = menu.sizeHint()
        menu.exec(self.tools_btn.mapToGlobal(QPoint(self.tools_btn.width() - size.width(), -size.height() - 6)))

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
