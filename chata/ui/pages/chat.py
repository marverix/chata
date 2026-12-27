import html
import shutil
import uuid
from dataclasses import asdict, replace
from pathlib import Path
from urllib.parse import unquote

from PySide6.QtCore import QLocale, QPoint, QStandardPaths, QTimer, Qt, Signal
from PySide6.QtGui import QActionGroup, QImage
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit,
    QPushButton, QSplitter, QVBoxLayout, QWidget, QWidgetAction,
)

from chata.ui import server_manager as sm
from chata.llm import reasoning
from chata.chat import attachments, documents, export, folder, pandoc, tools, web, websearch
from chata.chat.sessions import SessionStore
from chata.core.settings import Settings
from chata.models import downloader, layout
from chata.ui import markdown
from chata.ui.chat_worker import Approval, ChatWorker, ConvertRequest, DownloadRequest, SaveRequest
from chata.ui.kit import icons, theme
from chata.ui.kit.attachment_bar import AttachmentBar
from chata.ui.kit.removable_list import RemovableList
from chata.ui.kit.transcript import ModelMessage, Transcript, UserMessage


FONT_SIZES = (14, 16, 18, 20, 24)  # pixels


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
    tools_page_requested = Signal()  # a tool in the menu has to be set up first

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
        self.draft: tools.ChatTools | None = None  # tools chosen while no chat is open yet
        self.answer_folder = ""  # the folder of the chat being answered: where its save dialogs start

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
        self.send_btn.clicked.connect(self._send_clicked)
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

    def _create_session(self) -> int:
        chosen = (self.draft if self.session_id is None else None) or self._default_tools()
        sid = self.store.create()
        self.store.set_tools(sid, chosen)
        self.draft = None
        return sid

    def new_session(self) -> None:
        self.session_id = self._create_session()
        self._reload_sessions(self.session_id)
        self._refresh_tools()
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
        self._refresh_tools()
        self._render()
        self._update_badge()

    def _session_picked(self, item) -> None:
        self.session_id = item.data(Qt.ItemDataRole.UserRole) if item else None
        self.draft = None
        self._refresh_tools()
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
            if m.meta.get("stopped"):
                reply.add_note(self.tr("You stopped the reply"), "stop")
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
        return "file" if "tool" in used and used["tool"] not in (web.OPEN, web.DOWNLOAD) else "globe"

    def _folder_text(self, used: dict, running: bool) -> str:
        match used["tool"]:
            case folder.LIST:
                text = self.tr("Listing files: %1") if running else self.tr("Listed files: %1")
                what = used["path"] or "/"
            case folder.SEARCH:
                text = self.tr("Searching files for \"%1\"") if running else self.tr("Searched files for \"%1\"")
                what = used["query"]
            case web.OPEN:
                text = self.tr("Opening %1") if running else self.tr("Opened %1")
                what = self._short(used["path"])
                if used.get("part", 1) > 1:
                    what = self.tr("%1, part %2").replace("%1", what).replace("%2", str(used["part"]))
            case web.DOWNLOAD:
                if used.get("declined"):
                    return self.tr("You did not download %1").replace("%1", used["path"])
                if used.get("error"):
                    text = self.tr("Not downloaded: %1")
                else:
                    text = self.tr("Downloading %1") if running else self.tr("Downloaded %1")
                what = self._short(used["path"])
            case pandoc.CONVERT:
                if used.get("declined"):
                    return self.tr("You did not save %1").replace("%1", used["path"])
                text = self.tr("Converted: %1") if not used.get("error") else self.tr("Not converted: %1")
                what = used["path"]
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

    @staticmethod
    def _short(address: str) -> str:
        """An address or path that would not wrap in the bubble: readable, and cut in the middle."""
        address = unquote(address) if address.startswith("http") else address
        return address if len(address) <= 70 else f"{address[:45]}…{address[-22:]}"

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
        self._refresh_send()
        self.input.setEnabled(running)
        self.attach_btn.setEnabled(running)

    def _send_clicked(self) -> None:
        if self.answering is None:
            self.send()
        else:  # not on Enter: that must never cut a reply by accident
            self.worker.stop()
            self.send_btn.setEnabled(False)  # until the worker has ended

    def _refresh_send(self) -> None:
        """Send, or Stop while a reply is being written."""
        busy = self.answering is not None
        theme.set_flag(self.send_btn, "halt", busy)
        self.send_btn.setIcon(icons.icon("stop", theme.BAD) if busy else icons.icon("send", theme.BG))
        label = self.tr("Stop answering") if busy else self.tr("Send")
        self.send_btn.setToolTip(label)
        self.send_btn.setAccessibleName(label)
        self.send_btn.setEnabled(busy or self.manager.state == sm.RUNNING)

    def send(self) -> None:
        text = self.input.toPlainText().strip()
        chosen = self.attach_bar.paths() if self._images_supported() else []
        files = [asdict(d) for d in documents.fit(self.attach_bar.documents())]
        if (not text and not chosen and not files) or self.manager.state != sm.RUNNING or (self.worker and self.worker.isRunning()):
            return
        text = text or (self.tr("Summarize this file.") if files else self.tr("Describe this image."))
        if self.session_id is None:
            self.session_id = self._create_session()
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
        allowed = self._refresh_tools()
        history, brief, sent = [], [], set()
        for m in messages:
            content = short = m.content
            if m.role == "assistant":
                content = short = reasoning.split_stored(content)[1]
            elif m.meta.get("files"):  # unlike pictures, files go with every later request: follow-ups need them
                content = documents.prompt(content, m.meta["files"], sent)
                short = documents.describe(short, m.meta["files"], allowed.convert)
            history.append({"role": m.role, "content": content})
            brief.append({"role": m.role, "content": short})
        guarded = any(m.meta.get("files") or any(t.get("tool") in folder.NAMES for t in m.meta.get("tools", []))
                      for m in messages)
        attached = [f for m in messages for f in m.meta.get("files", [])]
        urls = [url for m in messages for url in (web.urls_in(m.content) if m.role == "user"
                                                  else m.meta.get("sources", []))]
        # A failed reply keeps only the trace of its tools.
        history, brief = ([m for m in each if m["content"]] for each in (history, brief))
        if image_parts:  # only the message being answered carries its pictures
            for each in (history, brief):
                each[-1]["content"] = [{"type": "text", "text": each[-1]["content"]}, *image_parts]
        sid = self.session_id
        self._remember_tools(self._chat_tools())  # this is now the last used chat
        self.answer_folder = allowed.folder
        search = ({"engines": list(allowed.engines), "api_key": self.settings.langsearch_api_key,
                   "lang": (self.settings.language or QLocale().name())[:2].lower() or "en"}
                  if allowed.engines else None)
        self.worker = ChatWorker(self.manager.base_url, self.manager.model_id, history, text, search, guarded,
                                 allowed.folder, allowed.save, attached, allowed.pages, allowed.download, urls,
                                 pandoc.installed() if allowed.convert else None, brief, self)
        self.worker.save_needed.connect(self._ask_save)
        self.worker.convert_needed.connect(self._ask_convert)
        self.worker.noted.connect(self._on_noted)
        self.worker.download_needed.connect(self._ask_download)
        self.worker.tool_started.connect(self._on_tool_started)
        self.worker.tool_done.connect(self._on_tool_done)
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
        self.answering = sid
        self._refresh_send()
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
    def _default_tools(self) -> tools.ChatTools:
        """What a new chat starts with: the internet choices of the last used one, nothing that touches files."""
        return tools.ChatTools(tuple(self.settings.enabled_tools), pages=self.settings.tool_pages)

    def _chat_tools(self) -> tools.ChatTools:
        """What the user chose for the chat on screen."""
        if self.session_id is None:
            return self.draft or self._default_tools()
        return self.store.tools(self.session_id) or self._default_tools()

    def _store_tools(self, chosen: tools.ChatTools) -> None:
        if self.session_id is None:
            self.draft = chosen
        else:
            self.store.set_tools(self.session_id, chosen)

    def _set_tools(self, **changes) -> None:
        """A choice the user made in the menu."""
        chosen = replace(self._chat_tools(), **changes)
        self._store_tools(chosen)
        self._remember_tools(chosen)
        self._refresh_tools()

    def _remember_tools(self, chosen: tools.ChatTools) -> None:
        st = self.settings
        if (st.enabled_tools, st.tool_pages) != (list(chosen.engines), chosen.pages):
            st.enabled_tools, st.tool_pages = list(chosen.engines), chosen.pages
            st.save()

    def _refresh_tools(self) -> tools.ChatTools:
        """Show the state on the button, and return what the model may use in this chat right now."""
        chosen = self._chat_tools()
        if chosen.folder and not Path(chosen.folder).is_dir():
            chosen = replace(chosen, folder="")
            self._store_tools(chosen)
        # An engine that cannot be used (LangSearch without a key) stays chosen, it is only left out.
        engines = tools.allowed(list(chosen.engines), self.settings.langsearch_api_key)
        names = {p.id: p.name for p in tools.PERMISSIONS}
        shown = [names[i] for i in engines]
        if chosen.folder:
            shown.append(self.tr("reading %1").replace("%1", chosen.folder))
        if chosen.save:
            shown.append(self.tr("creating documents"))
        convert = chosen.convert and pandoc.installed() is not None  # stays chosen, like an engine without a key
        if convert:
            shown.append(self.tr("converting files"))
        if chosen.pages:
            shown.append(self.tr("opening web pages"))
        if chosen.download:
            shown.append(self.tr("downloading files"))
        theme.set_flag(self.tools_btn, "on", bool(shown))
        self.tools_btn.setToolTip(
            self.tr("Tools: allowed for the model: %1").replace("%1", ", ".join(shown))
            if shown else self.tr("Tools: none allowed for the model"))
        return replace(chosen, engines=tuple(engines), convert=convert)

    def _open_tools(self) -> None:
        """A menu that stays open while the user ticks permissions for this chat. What the model searches for is
        sent to the engines allowed here, and to no other place."""
        key = self.settings.langsearch_api_key
        self._refresh_tools()
        menu = QMenu(self)
        menu.setMinimumWidth(300)

        def row(widget: QWidget) -> None:
            action = QWidgetAction(menu)
            action.setDefaultWidget(widget)
            menu.addAction(action)

        def link(text: str, clicked) -> None:
            button = QPushButton(text)
            button.setObjectName("MenuLink")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda: (menu.close(), clicked()))
            row(button)

        title = QLabel(self.tr("Internet"))
        title.setObjectName("MenuTitle")
        row(title)
        none = QCheckBox(self.tr("Don't allow"))
        row(none)
        boxes: dict[str, QCheckBox] = {}
        for perm in tools.PERMISSIONS:
            boxes[perm.id] = QCheckBox(self.tr("Allow %1").replace("%1", perm.name))
            row(boxes[perm.id])
            if not tools.available(perm.id, key):
                boxes[perm.id].setEnabled(False)
                link(self.tr("Set up %1 in Tools…").replace("%1", perm.name), self.tools_page_requested.emit)
        pages = QCheckBox(self.tr("Allow opening web pages"))
        row(pages)
        downloading = QCheckBox(self.tr("Allow downloading files (asks every time)"))
        row(downloading)

        title = QLabel(self.tr("Files on this computer"))
        title.setObjectName("MenuTitle")
        row(title)
        no_folder = QCheckBox(self.tr("Don't allow"))
        row(no_folder)
        reading = QCheckBox()
        row(reading)
        if self._chat_tools().folder:  # ticking it off is "Don't allow"; another folder has its own line
            link(self.tr("Choose another folder…"), self._choose_folder)
        saving = QCheckBox(self.tr("Allow creating documents (asks every time)"))
        row(saving)
        converting = QCheckBox(self.tr("Allow converting files (asks every time)"))
        row(converting)
        if pandoc.installed() is None:
            converting.setEnabled(False)
            link(self.tr("Set up %1 in Tools…").replace("%1", "pandoc"), self.tools_page_requested.emit)
        for box in (none, *boxes.values(), pages, downloading, no_folder, reading, saving, converting):
            box.setObjectName("MenuCheck")

        def sync() -> None:
            chosen = self._chat_tools()
            usable = tools.allowed(list(chosen.engines), key)
            convert = chosen.convert and converting.isEnabled()
            no_folder.setChecked(not chosen.folder and not chosen.save and not convert)
            saving.setChecked(chosen.save)
            converting.setChecked(convert)
            reading.setChecked(bool(chosen.folder))
            name = Path(chosen.folder).name or chosen.folder
            reading.setText(self.tr("Allow reading \"%1\"").replace("%1", name) if chosen.folder
                            else self.tr("Allow reading a folder…"))
            none.setChecked(not (usable or chosen.pages or chosen.download))
            pages.setChecked(chosen.pages)
            downloading.setChecked(chosen.download)
            for tool_id, box in boxes.items():
                box.setChecked(tool_id in usable)

        def change(**changes) -> None:
            self._set_tools(**changes)
            sync()

        def engine_clicked(tool_id: str, on: bool) -> None:
            engines = set(self._chat_tools().engines)
            engines = engines | {tool_id} if on else engines - {tool_id}
            change(engines=tuple(i for i in tools.IDS if i in engines))

        def reading_clicked(on: bool) -> None:
            if on:
                menu.close()
                self._choose_folder()
            else:
                change(folder="")

        pages.clicked.connect(lambda on: change(pages=on))
        downloading.clicked.connect(lambda on: change(download=on))
        saving.clicked.connect(lambda on: change(save=on))
        converting.clicked.connect(lambda on: change(convert=on))
        no_folder.clicked.connect(lambda: change(folder="", save=False, convert=False))
        reading.clicked.connect(reading_clicked)
        none.clicked.connect(lambda: change(engines=(), pages=False, download=False))
        for tool_id, box in boxes.items():
            box.clicked.connect(lambda on, t=tool_id: engine_clicked(t, on))
        sync()
        menu.adjustSize()
        size = menu.sizeHint()
        menu.exec(self.tools_btn.mapToGlobal(QPoint(self.tools_btn.width() - size.width(), -size.height() - 6)))

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, self.tr("Folder the model may read"),
                                                  self._chat_tools().folder)
        if chosen:
            self._set_tools(folder=str(Path(chosen).resolve()))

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

    def _on_tool_started(self, used: dict) -> None:
        self.searching = True
        self.trace.append(used)
        self._update_tools()
        self._update_live()

    def _on_tool_done(self, error: str) -> None:
        self.searching = False
        self.trace[-1]["error"] = error
        self._update_tools()
        self._update_live()

    def _on_tools_unusable(self) -> None:
        self.notice = self.tr("This model cannot use tools, so it cannot open pages or folders, or save files. "
                              "Attach files to the message instead.")
        self._render()

    def _on_noted(self, used: dict) -> None:
        self.trace.append(used)
        self._update_tools()
        self._update_live()

    def _ask_download(self, request: DownloadRequest) -> None:
        try:
            title = next((s.title for s in self.store.sessions() if s.id == self.answering), "")
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle(self.tr("Chata"))
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText(self.tr("In the chat \"%1\" the model wants to download this file:").replace("%1", title)
                        + f"\n\n{request.url}")
            box.setInformativeText(self.tr(
                "Files from the internet can be harmful. Chata only saves it, it never opens or runs it."))
            accept = box.addButton(self.tr("Download…"), QMessageBox.ButtonRole.AcceptRole)
            box.setDefaultButton(box.addButton(self.tr("Don't download"), QMessageBox.ButtonRole.RejectRole))
            QApplication.alert(self.window())
            box.exec()
            if box.clickedButton() is not accept:
                return
            start = self.answer_folder or QStandardPaths.writableLocation(
                QStandardPaths.StandardLocation.DownloadLocation)
            suggested = export.unused(Path(start) / web.file_name(request.url))  # never overwrites unasked
            request.path, _ = QFileDialog.getSaveFileName(self, self.tr("Save the file"), str(suggested))
        finally:
            request.answered.set()  # the worker waits for this, whatever happened here

    def _ask_save(self, request: SaveRequest) -> None:
        try:
            if self._confirm_save(request.proposal):
                self._save_as(request)
        finally:
            request.answered.set()  # the worker waits for this, whatever happened here

    def _ask_convert(self, request: ConvertRequest) -> None:
        try:
            title = next((s.title for s in self.store.sessions() if s.id == self.answering), "")
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle(self.tr("Chata"))
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText(self.tr("In the chat \"%1\" the model converted %2 to %3.").replace("%3", request.result.name)
                        .replace("%2", request.source).replace("%1", title))
            if request.text_only:
                box.setInformativeText(self.tr("Only the text of the original could be taken: its layout and "
                                               "pictures are not in the result."))
            accept = box.addButton(self.tr("Save…"), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(self.tr("Don't save"), QMessageBox.ButtonRole.RejectRole)
            QApplication.alert(self.window())
            box.exec()
            if box.clickedButton() is accept and (path := self._pick_document(request.result.name)):
                try:
                    shutil.copyfile(request.result, path)
                    request.path = str(path)
                except OSError as e:
                    request.error = str(e)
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

    def _pick_document(self, name: str, also: tuple[str, ...] = ()) -> Path | None:
        """Where to save a file the model offers, as `name` suggests (`also`: other formats the user may type);
        None if the user cancels."""
        start = self.answer_folder or QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation)
        suffix = Path(name).suffix
        chosen, _ = QFileDialog.getSaveFileName(
            self, self.tr("Save the document"), str(export.unused(Path(start) / name)), f"*{suffix}")
        if not chosen:
            return None
        path = Path(chosen)
        typed = path.suffix.lower()
        if typed != suffix and typed not in also:  # the dialog did not ask about this name, so do not overwrite
            path = export.unused(path.with_name(path.name + suffix))
        return path

    def _save_as(self, request: SaveRequest) -> None:
        path = self._pick_document(request.proposal.name, export.SUFFIXES)
        if path is None:
            return
        try:
            export.write(path, request.proposal)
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
        stopped = self.worker.cancelled.is_set()
        if stopped:
            self.notice = ""
        if self.reply or self.thinking or self.trace or stopped:
            answer = self.reply
            if self.found:
                answer += "\n\n" + websearch.sources_markdown(self.found, self.tr("Sources"))
            meta = {"model": self.model, "tools": self.trace}
            if stopped:
                meta["stopped"] = True
            if self.found:  # a later question may want one of these pages opened
                meta["sources"] = [r.url for r in self.found]
            self.store.add(sid, "assistant", reasoning.compose(self.thinking.strip(), answer), meta=meta)
            if "live" in self.expanded:  # keep the block open under its new, stored key
                self.expanded.add(f"{sid}:{len(self.store.messages(sid)) - 1}")
        self.expanded.discard("live")
        self.reply = self.thinking = ""
        self.searching, self.trace, self.found = False, [], []
        self.answering = None
        self._refresh_send()
        if sid == self.session_id:
            self._render()
        self.unread.add(sid)
        self._update_badge()  # drops it again if the user is watching
        window = self.window()
        if not window.isVisible() or window.isMinimized() or not window.isActiveWindow():
            title = next((s.title for s in self.store.sessions() if s.id == sid), "")
            self.answered_away.emit(sid, title, not self.error)
