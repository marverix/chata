import html
import json

import httpx
from PySide6.QtCore import QLocale, QPoint, QUrl, Qt, QThread, Signal
from PySide6.QtGui import QActionGroup, QDesktopServices
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QPlainTextEdit,
    QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget,
)

from chata.ui import server_manager as sm
from chata.llm import reasoning
from chata.chat import websearch
from chata.chat.sessions import SessionStore
from chata.core.settings import Settings
from chata.ui import markdown
from chata.ui.kit import icons, theme
from chata.ui.kit.widgets import chip


MAX_SEARCHES = 3  # per answer, when the model calls the search tool itself


class ChatWorker(QThread):
    token = Signal(str)
    thought = Signal(str)  # a piece of the model's reasoning
    failed = Signal(str)
    truncated = Signal(str)  # the reply ended early: "length" (token limit) or "repetition" (model looped)
    status = Signal(str)  # what the worker is doing before the first token
    notice = Signal(str)  # a problem that does not stop the answer (e.g. search failed)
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
        """The model may call `web_search` (a few times at most); we run it and hand the results back."""
        messages = list(self.messages)
        question = messages[-1]["content"]
        found: list[websearch.Result] = []  # every result so far; the [n] numbers refer to this list
        searches = 0
        while True:
            offered = [websearch.tool()] if searches < MAX_SEARCHES else None  # then it has to answer
            done = self._stream(messages, offered)
            if done is None:
                return
            text, calls = done
            calls = [c for c in calls if c["function"]["name"] == websearch.TOOL_NAME]
            if not calls or offered is None:
                return
            messages.append({"role": "assistant", "content": text, "tool_calls": calls})
            for call in calls:
                searches += 1
                self.status.emit("search")
                query = websearch.tool_query(call["function"]["arguments"]) or question[:200]
                try:
                    results = websearch.search(query, self.search["engine"], self.search["api_key"],
                                               lang=self.search["lang"])
                except websearch.SearchError as e:
                    self.notice.emit(str(e))
                    content = f"The web search failed: {e}"
                else:
                    numbered = []
                    for r in results:
                        if r not in found:
                            found.append(r)
                        numbered.append((found.index(r) + 1, r))
                    self.sources.emit(list(found))
                    content = websearch.tool_result(numbered)
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": content})
            self.status.emit("answer")

    def _with_search(self) -> list[dict]:
        """The history with web results put in front of the last question; unchanged if search fails."""
        question = self.messages[-1]["content"]
        try:
            self.status.emit("search")
            query = self._query(question)
            results = websearch.search(query, self.search["engine"], self.search["api_key"], lang=self.search["lang"])
        except websearch.SearchError as e:
            self.notice.emit(str(e))
            return self.messages
        if not results:
            self.notice.emit("No web results.")
            return self.messages
        self.sources.emit(results)
        self.status.emit("answer")
        last = {"role": "user", "content": websearch.context_prompt(question, query, results)}
        return [*self.messages[:-1], last]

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

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.submitted.emit()
            return
        super().keyPressEvent(e)


class ChatPage(QWidget):
    def __init__(self, manager: sm.ServerManager, store: SessionStore, start_server, settings: Settings):
        super().__init__()
        self.manager, self.store, self.start_server, self.settings = manager, store, start_server, settings
        self.session_id: int | None = None
        self.worker: ChatWorker | None = None
        self.reply = ""
        self.thinking = ""
        self.expanded: set[str] = set()  # transcript keys of reasoning blocks the user opened
        self.error = ""
        self.notice = ""
        self.activity = ""
        self.found: list = []

        self.banner = QFrame()
        self.banner.setObjectName("Banner")
        brow = QHBoxLayout(self.banner)
        self.banner_label = QLabel(self.tr("The server is not running."))
        self.banner_btn = QPushButton(self.tr("Start server"))
        self.banner_btn.clicked.connect(start_server)
        theme.set_primary(self.banner_btn, True)
        brow.addWidget(self.banner_label, 1)
        brow.addWidget(self.banner_btn)

        self.sessions = QListWidget()
        self.sessions.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sessions.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.sessions.currentItemChanged.connect(self._session_picked)
        new_btn = QPushButton(self.tr("New chat"))
        new_btn.setIcon(icons.icon("plus", theme.INK))
        new_btn.clicked.connect(self.new_session)
        del_btn = QPushButton(self.tr("Delete"))
        del_btn.clicked.connect(self.delete_session)
        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(new_btn)
        sl.addWidget(self.sessions, 1)
        sl.addWidget(del_btn)

        self.transcript = QTextBrowser(openLinks=False)
        self.transcript.anchorClicked.connect(self._anchor)
        self.search_btn = chip(self.tr("Search the web"), icon=icons.icon("globe", theme.INK))
        self.search_btn.setToolTip(self.tr(
            "Lets the model search the web with the engine you pick here: it decides when, or, if it cannot "
            "call tools, every message is searched. What it searches for is sent to that engine."))
        self.search_btn.clicked.connect(self._pick_search)
        self._refresh_search()
        self.input = InputBox(placeholderText=self.tr("Message (Enter sends, Shift+Enter adds a line)"))
        self.input.setFixedHeight(52)
        self.input.submitted.connect(self.send)
        self.send_btn = QPushButton()
        self.send_btn.setObjectName("SendBtn")
        self.send_btn.setIcon(icons.icon("send", theme.BG))
        self.send_btn.setToolTip(self.tr("Send"))
        self.send_btn.clicked.connect(self.send)
        theme.set_primary(self.send_btn, True)
        irow = QHBoxLayout()
        irow.addWidget(self.input, 1)
        irow.setSpacing(10)
        irow.addWidget(self.search_btn, 0, Qt.AlignmentFlag.AlignBottom)
        irow.addWidget(self.send_btn, 0, Qt.AlignmentFlag.AlignBottom)
        main = QWidget()
        ml = QVBoxLayout(main)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(self.transcript, 1)
        ml.addLayout(irow)

        split = QSplitter()
        split.addWidget(side)
        split.addWidget(main)
        split.setSizes([200, 700])
        lay = QVBoxLayout(self)
        lay.addWidget(self.banner)
        lay.addWidget(split, 1)

        manager.state_changed.connect(self._server_changed)
        self._reload_sessions()
        self._server_changed()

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

    def delete_session(self) -> None:
        if self.session_id is not None:
            self.store.delete(self.session_id)
            self.session_id = None
            self._reload_sessions()
            self._render()

    def _session_picked(self, item) -> None:
        self.session_id = item.data(Qt.ItemDataRole.UserRole) if item else None
        self._render()

    def _render(self, keep_scroll: bool = False) -> None:
        if self.session_id is None:
            self.transcript.clear()
            return
        parts = []
        for i, m in enumerate(self.store.messages(self.session_id)):
            if m.role == "user":
                parts.append(markdown.user_bubble(m.content))
                continue
            thinking, answer = reasoning.split_stored(m.content)
            key = f"{self.session_id}:{i}"
            parts.append(self._reply_html(key, thinking, answer, live=False))
        if self.worker and self.worker.isRunning():
            parts.append(self._reply_html("live", self.thinking, self.reply or self.activity, live=True) + "<p>▍</p>")
        if self.notice:
            parts.append(f'<p style="color: {markdown.MUTED}">ⓘ {html.escape(self.notice)}</p>')
        if self.error:
            parts.append(f'<p style="color: {theme.BAD}">⚠ {html.escape(self.error)}</p>')
        bar = self.transcript.verticalScrollBar()
        position = bar.value()
        self.transcript.setHtml("".join(parts))
        bar.setValue(position if keep_scroll else bar.maximum())

    def _reply_html(self, key: str, thinking: str, answer: str, live: bool) -> str:
        out = ""
        if thinking:
            label = self.tr("Thinking…") if live and not self.reply else self.tr("Thinking")
            out += markdown.thinking_block(key, thinking, label, key in self.expanded, live)
        render = markdown.streaming_html if live else markdown.to_html
        return out + (render(answer) if answer else "")

    def _anchor(self, url: QUrl) -> None:
        if url.scheme() == "think":
            key = url.toString()[len("think:"):]
            self.expanded ^= {key}
            self._render(keep_scroll=True)
        else:
            QDesktopServices.openUrl(url)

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

    def send(self) -> None:
        text = self.input.toPlainText().strip()
        if not text or self.manager.state != sm.RUNNING or (self.worker and self.worker.isRunning()):
            return
        if self.session_id is None:
            self.session_id = self.store.create()
        if not self.store.messages(self.session_id):
            self.store.set_title(self.session_id, text.splitlines()[0][:40])
        self.store.add(self.session_id, "user", text)
        self.input.clear()
        self.reply = self.thinking = self.error = self.notice = self.activity = ""
        self.found = []
        # The model gets its earlier answers without their reasoning.
        history = [{"role": m.role, "content": reasoning.split_stored(m.content)[1] if m.role == "assistant" else m.content}
                   for m in self.store.messages(self.session_id)]
        sid = self.session_id
        self._refresh_search()
        search = ({"engine": self.settings.search_engine, "api_key": self.settings.langsearch_api_key,
                   "lang": (self.settings.language or QLocale().name())[:2].lower() or "en"}
                  if self.settings.web_search else None)
        self.worker = ChatWorker(self.manager.base_url, self.manager.model_id, history, search, self)
        self.worker.status.connect(self._on_status)
        self.worker.notice.connect(self._on_notice)
        self.worker.sources.connect(self._on_sources)
        self.worker.truncated.connect(self._on_truncated)
        self.worker.token.connect(self._on_token)
        self.worker.thought.connect(self._on_thought)
        self.worker.failed.connect(lambda err: self._on_failed(sid, err))
        self.worker.finished.connect(lambda: self._on_finished(sid))
        self.send_btn.setEnabled(False)
        self.worker.start()
        self._reload_sessions(sid)
        self._render()

    # --- web search choice ----------------------------------------------------
    def _engine_names(self) -> dict[str, str]:
        return {websearch.WIKIPEDIA: "Wikipedia", websearch.LANGSEARCH: "LangSearch"}

    def _refresh_search(self) -> None:
        """Show the current choice on the button. An engine whose key was removed in Settings falls back
        to Wikipedia, so the label always tells where the next message would go."""
        st = self.settings
        if not websearch.usable(st.search_engine, st.langsearch_api_key):
            st.search_engine = websearch.WIKIPEDIA
            st.save()
        self.search_btn.setChecked(st.web_search)
        self.search_btn.setText(self._engine_names()[st.search_engine] if st.web_search else self.tr("Search the web"))

    def _pick_search(self) -> None:
        self._refresh_search()  # the click toggled the chip; the menu decides, not the click
        st = self.settings
        menu = QMenu(self)
        group = QActionGroup(menu)
        choices = [(self.tr("No web search"), None, True)]
        for engine, name in self._engine_names().items():
            ok = websearch.usable(engine, st.langsearch_api_key)
            label = name if ok else self.tr("%1 (add an API key in Settings)").replace("%1", name)
            choices.append((label, engine, ok))
        for label, engine, ok in choices:
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setEnabled(ok)
            action.setChecked(engine == st.search_engine if engine and st.web_search else engine is None and not st.web_search)
            action.setData(engine)
            group.addAction(action)
        menu.adjustSize()
        chosen = menu.exec(self.search_btn.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 6)))
        if chosen is None:
            return
        engine = chosen.data()
        st.web_search = engine is not None
        if engine:
            st.search_engine = engine
        st.save()
        self._refresh_search()

    def showEvent(self, event) -> None:  # the key may have been changed in Settings meanwhile
        self._refresh_search()
        super().showEvent(event)

    def _on_status(self, stage: str) -> None:
        self.activity = self.tr("Searching the web…") if stage == "search" else self.tr("Answering…")
        self._render()

    def _on_notice(self, text: str) -> None:
        self.notice = self.tr("Web search did not run, answering without it: %1").replace("%1", text)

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
        self._render(keep_scroll="live" in self.expanded)

    def _on_token(self, tok: str) -> None:
        self.reply += tok
        self._render()

    def _on_failed(self, sid: int, err: str) -> None:
        self.error = err

    def _on_finished(self, sid: int) -> None:
        if self.reply or self.thinking:
            answer = self.reply
            if self.found:
                answer += "\n\n" + websearch.sources_markdown(self.found, self.tr("Sources"))
            self.store.add(sid, "assistant", reasoning.compose(self.thinking.strip(), answer))
            if "live" in self.expanded:  # keep the block open under its new, stored key
                self.expanded.add(f"{sid}:{len(self.store.messages(sid)) - 1}")
        self.expanded.discard("live")
        self.reply = self.thinking = self.activity = ""
        self.found = []
        self.send_btn.setEnabled(self.manager.state == sm.RUNNING)
        if sid == self.session_id:
            self._render()
