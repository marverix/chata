"""The thread that talks to the server for one answer, runs the tools the model calls and asks the page
(through signals) whenever the user has to decide something.
"""
import json
import socket
import tempfile
import threading
from pathlib import Path

import httpx
from PySide6.QtCore import QThread, Signal

from chata.chat import documents, export, folder, pandoc, web, websearch


MAX_SEARCHES = 3  # per answer, when the model calls the search tool itself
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


class DownloadRequest:
    """A file the model wants to download; the worker waits for the user to say where, or no."""

    def __init__(self, url: str):
        self.url = url
        self.path = ""  # chosen by the user; empty: they do not want it
        self.answered = threading.Event()


class ConvertRequest:
    """A converted file waiting in a temporary place; the worker waits for the user to say where, or no."""

    def __init__(self, source: str, result: Path, text_only: bool):
        self.source, self.result, self.text_only = source, result, text_only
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
    tool_started = Signal(object)  # the trace entry: {"tool", "path", and for some "query" or "part"}
    tool_done = Signal(str)  # why it failed, or ""
    download_needed = Signal(object)  # DownloadRequest
    noted = Signal(object)  # a finished trace entry: something that was not done, or a saved document
    tools_unusable = Signal()  # file tools are allowed but the model cannot call tools
    save_needed = Signal(object)  # SaveRequest
    convert_needed = Signal(object)  # ConvertRequest

    def __init__(self, base_url: str, model: str, messages: list[dict], question: str,
                 search: dict | None = None, guarded: bool = False, root: str = "", can_save: bool = False,
                 attached: list[dict] | None = None, pages: bool = False, downloads: bool = False,
                 urls: list[str] | None = None, converter: Path | None = None,
                 brief: list[dict] | None = None, parent=None):
        """`question` is what the user typed, without attached files. `guarded`: the chat holds files, so
        nothing goes to a search engine before the user has seen it and agreed. `root`: the folder the model
        may read. `can_save`: it may propose documents, also as copies of the `attached` files. `pages` and `downloads`: it may use
        the web addresses in `urls` (earlier search results and the user's links) and those it finds now.
        `converter`: the pandoc program, if it may convert the `attached` files and those in `root`.
        `brief`: `messages` with attached files only described, for a model that can read them with a tool."""
        super().__init__(parent)
        self.base_url, self.model, self.messages, self.search = base_url, model, messages, search
        self.question, self.guarded, self.root = question, guarded, root
        self.can_save, self.attached = can_save, {f["name"]: f for f in attached or []}
        self.saves = self.conversions = 0
        self.converter, self.brief = converter, brief
        self.cancelled = threading.Event()  # the user pressed Stop
        self._socket: socket.socket | None = None  # of the request being streamed
        self.pages, self.downloads, self.allowed = pages, downloads, web.Allowed(urls or [])
        self.file_links = web.Allowed()  # found on opened pages: may be downloaded, not opened
        self.loaded: dict[str, tuple[str, list[str]]] = {}  # url: (text, links) of opened pages
        self.declined = False

    def stop(self) -> None:
        """Called by the GUI thread. Cutting the connection ends a read that may otherwise wait for the next
        keepalive, and tells the server to stop generating."""
        self.cancelled.set()
        if connection := self._socket:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # already closed

    def run(self) -> None:
        try:
            local = self.root or self.can_save or self.converter or self.pages or self.downloads
            if (self.search or local or self.attached) and self._model_calls_tools():
                self._run_with_tool()
                return
            if local:
                self.tools_unusable.emit()
            self._stream(self._with_search() if self.search else self.messages)
        except (httpx.HTTPError, ValueError) as e:
            if not self.cancelled.is_set():  # a cut connection is what was asked for
                self.failed.emit(str(e))

    def _model_calls_tools(self) -> bool:
        """Does the server's model have a chat template for tools? Then it decides itself when to search."""
        try:
            r = httpx.get(self.base_url.removesuffix("/v1") + "/health", timeout=5)
            return bool(r.json().get("tools"))
        except (httpx.HTTPError, ValueError):
            return False

    def _stream(self, messages: list[dict], tools: list[dict] | None = None, shown: bool = True,
                **options) -> tuple[str, list[dict]] | None:
        """One streamed completion. Returns (the text written, the tool calls made), or None after a failure or
        Stop. `shown`: pass the text on to the page as it arrives."""
        # No max_tokens unless given: the server applies its own, larger limit.
        body = {"model": self.model, "messages": messages, "stream": True, **options}
        if tools:
            body["tools"] = tools
        text, calls = "", {}
        if self.cancelled.is_set():
            return None
        with httpx.stream("POST", f"{self.base_url}/chat/completions", json=body, timeout=None) as r:
            r.raise_for_status()
            network = r.extensions.get("network_stream")
            self._socket = network.get_extra_info("socket") if network else None
            try:
                for line in r.iter_lines():
                    if self.cancelled.is_set():
                        return None
                    if not line.startswith("data: ") or line.endswith("[DONE]"):
                        continue
                    event = json.loads(line[6:])
                    if "error" in event:
                        self.failed.emit(event["error"].get("message", "error"))
                        return None
                    choice = event["choices"][0]
                    if shown and choice.get("finish_reason") == "length":
                        self.truncated.emit(choice.get("chata_stop") or "length")
                    delta = choice["delta"]
                    if shown and delta.get("reasoning_content"):
                        self.thought.emit(delta["reasoning_content"])
                    if delta.get("content"):
                        text += delta["content"]
                        if shown:
                            self.token.emit(delta["content"])
                    for call in delta.get("tool_calls") or []:  # the server sends each call whole
                        calls[call["index"]] = {k: v for k, v in call.items() if k != "index"}
            finally:
                self._socket = None
        return None if self.cancelled.is_set() else (text, [calls[i] for i in sorted(calls)])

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
        messages = list(self.brief or self.messages)
        found: list[websearch.Result] = []  # every result so far; the [n] numbers refer to this list
        searches = steps = read = opened = downloaded = 0
        engines = self.search["engines"] if self.search else []
        while True:
            offered = [websearch.tool(e) for e in engines] if searches < MAX_SEARCHES else []
            if self.root and steps < folder.MAX_STEPS and read < folder.MAX_ANSWER_CHARS:
                offered += folder.definitions()
            if self.attached and steps < folder.MAX_STEPS and read < folder.MAX_ANSWER_CHARS:
                offered.append(documents.definition())
            converting = self.converter and (self.root or self.attached)  # there must be something to convert
            if converting and self.conversions < pandoc.MAX_CONVERSIONS:
                offered.append(pandoc.definition())
            if self.can_save and self.saves < export.MAX_SAVES:
                offered.append(export.definition(copies=not converting))
            offered += web.definitions(
                self.pages and opened < web.MAX_PAGES and read < folder.MAX_ANSWER_CHARS,
                self.downloads and downloaded < web.MAX_DOWNLOADS)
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
                if self.cancelled.is_set():
                    return
                name, raw = call["function"]["name"], call["function"]["arguments"]
                if name == web.OPEN:
                    opened += 1
                    if opened > web.MAX_PAGES or read >= folder.MAX_ANSWER_CHARS:
                        content = "No more pages can be opened for this answer. Answer with what you have."
                    else:
                        content = self._open_page(web.arguments(raw))
                        read += len(content)
                elif name == web.DOWNLOAD:
                    downloaded += 1
                    if downloaded > web.MAX_DOWNLOADS:
                        content = "No more files can be downloaded for this answer."
                    else:
                        content = self._download(web.arguments(raw)["url"])
                        if content.startswith("The user chose not"):
                            downloaded = web.MAX_DOWNLOADS  # no more offers
                elif name == documents.READ:
                    steps += 1
                    if steps > folder.MAX_STEPS or read >= folder.MAX_ANSWER_CHARS:
                        content = "No more files can be opened for this answer. Answer with what you have."
                    else:
                        content = self._read_attachment(documents.arguments(raw))
                        read += len(content)
                elif name == pandoc.CONVERT:
                    content = self._convert(pandoc.arguments(raw))
                elif name == export.SAVE:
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
        self.tool_started.emit({"tool": name, **args})
        content, error = folder.run(self.root, name, args)
        if name == folder.READ and not error:
            if self.converter:
                content += pandoc.hint(args["path"])
            elif self.can_save:
                content += export.copy_hint(args["path"])
        self.guarded = True  # from here on the model knows what is in the folder
        self.tool_done.emit(error)
        return content

    def _read_attachment(self, args: dict) -> str:
        name, part = args["name"], args["part"]
        attached = self.attached.get(name) or self.attached.get(Path(name).name)
        entry = {"tool": documents.READ, "path": name, "part": part}
        if not attached:
            self.noted.emit({**entry, "error": "no such file"})
            return f"There is no attached file called {name}. Attached: {', '.join(self.attached)}."
        self.tool_started.emit(entry)
        content = documents.read_part(attached, part)
        if self.converter:
            content += pandoc.hint(attached["name"])
        elif self.can_save:
            content += export.copy_hint(attached["name"])
        self.tool_done.emit("")
        return content

    def _open_page(self, args: dict) -> str:
        entry = {"tool": web.OPEN, "path": args["url"], "part": args["part"]}
        try:
            url = self.allowed.get(args["url"])
        except web.WebError as e:
            self.noted.emit({**entry, "error": str(e)})
            return str(e)
        self.tool_started.emit({**entry, "path": url})
        try:
            if url not in self.loaded:
                self.loaded[url] = web.read_page(url, cancelled=self.cancelled.is_set)
                self.file_links.add(self.loaded[url][1])
            content = web.page_part(url, *self.loaded[url], args["part"])
        except web.WebError as e:
            self.tool_done.emit(str(e))
            return f"The page could not be read: {e}"
        self.tool_done.emit("")
        return content

    def _download(self, asked: str) -> str:
        try:
            try:
                url = self.allowed.get(asked)
            except web.WebError:
                url = self.file_links.get(asked)
        except web.WebError as e:
            self.noted.emit({"tool": web.DOWNLOAD, "path": asked, "error": str(e)})
            return str(e)
        request = DownloadRequest(url)
        self.download_needed.emit(request)
        request.answered.wait()
        if not request.path:
            self.noted.emit({"tool": web.DOWNLOAD, "path": web.file_name(url), "declined": True})
            return "The user chose not to download the file."
        self.tool_started.emit({"tool": web.DOWNLOAD, "path": request.path})
        try:
            web.download(url, Path(request.path), cancelled=self.cancelled.is_set)
        except web.WebError as e:
            self.tool_done.emit(str(e))
            return f"The download failed: {e}"
        self.tool_done.emit("")
        return f"The file was saved as {Path(request.path).name}."

    def _save(self, args: dict) -> str:
        """Have the user look at the proposed document; returns what the model is told."""
        self.saves += 1
        try:
            proposal = self._proposal(args)
        except folder.FolderError as e:
            self.noted.emit({"tool": export.SAVE, "path": export.safe_name(args["filename"]), "error": str(e)})
            return f"Nothing was saved: {e}"
        request = SaveRequest(proposal)
        self.save_needed.emit(request)
        request.answered.wait()
        entry = {"tool": export.SAVE, "path": request.path or proposal.name, "error": request.error,
                 "declined": not request.path and not request.error}
        self.noted.emit(entry)
        if request.path:
            return f"The user saved the document as {Path(request.path).name}. Do not repeat its content."
        self.saves = export.MAX_SAVES  # no more offers
        return f"Saving failed: {request.error}" if request.error else "The user chose not to save the document."

    def _convert(self, args: dict) -> str:
        """Run pandoc and let the user place the result; returns what the model is told."""
        self.conversions += 1
        entry = {"tool": pandoc.CONVERT, "path": args["filename"], "error": "", "declined": False}
        with tempfile.TemporaryDirectory() as work:
            try:
                name = pandoc.result_name(args["filename"])
                source = self._source(args["source"], Path(work))
                result = Path(work) / "result" / name
                result.parent.mkdir()
                text_only = pandoc.convert(self.converter, source, result, self.cancelled.is_set)
            except (pandoc.PandocError, folder.FolderError, OSError) as e:
                self.noted.emit({**entry, "error": str(e)})
                return f"Nothing was converted: {e}"
            request = ConvertRequest(source.name, result, text_only)
            self.convert_needed.emit(request)
            request.answered.wait()  # the file must stay until the user has decided
        self.noted.emit({**entry, "path": request.path or name, "error": request.error,
                         "declined": not request.path and not request.error})
        if request.path:
            return f"The user saved the converted file as {Path(request.path).name}."
        self.conversions = pandoc.MAX_CONVERSIONS  # no more offers
        return f"Saving failed: {request.error}" if request.error else "The user chose not to save the file."

    def _source(self, asked: str, work: Path) -> Path:
        """The file the model means: an attached one, or one in the folder."""
        attached = self.attached.get(asked) or self.attached.get(Path(asked).name)
        if attached:
            path = Path(attached.get("path") or "")
            if attached.get("path") and path.is_file():
                return path
            if attached.get("truncated"):
                raise folder.FolderError("The attached file is gone and only its beginning is left.")
            copy = work / Path(attached["name"]).with_suffix(".txt").name  # what the chat still has: its text
            copy.write_text(attached["text"], encoding="utf-8")
            return copy
        if not self.root:
            raise folder.FolderError(f"There is no file called {asked}.")
        return folder.file_of(self.root, asked)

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
        self.allowed.add(r.url for r in results)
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
        if self.cancelled.is_set() or not self._may_search(engine, query):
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
        try:  # streamed, so that Stop can cut it; room for reasoning before the query
            done = self._stream(ask, shown=False, max_tokens=256, temperature=0)
        except (httpx.HTTPError, ValueError, KeyError):
            done = None
        return websearch.clean_query(done[0], question) if done else question[:200]
