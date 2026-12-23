import html
import threading

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QProgressBar, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from chata.models import downloader, hf
from chata.system import estimate
from chata.models.downloader import Status
from chata.system.estimate import Verdict
from chata.system.hardware import HardwareInfo
from chata.core.settings import Settings
from chata.ui.kit import icons, theme
from chata.ui.kit.widgets import chip, muted_label, status_html
from chata.ui.workers import Worker

CLIENT_SORTS = ("params_desc", "params_asc")  # orderings the Hub cannot do for us
VERDICT_COLORS = {Verdict.COMFORTABLE: theme.OK, Verdict.TIGHT: theme.WARN, Verdict.TOO_LARGE: theme.BAD}


class ModelsPage(QWidget):
    model_ready = Signal(str)  # repo id of a model that is downloaded and selected
    use_requested = Signal(str)  # repo id the user wants the server to run
    stage_changed = Signal(str, str)  # (stage, repo id), emitted from the worker thread

    def __init__(self, hw: HardwareInfo, settings: Settings, get_capacity, server_uses):
        super().__init__()
        self.hw, self.settings, self.get_capacity = hw, settings, get_capacity
        self.server_uses = server_uses  # server_uses(repo_id) -> True while the server runs this model
        self.all_hits: list[hf.ModelHit] = []  # everything the last search returned
        self.hits: list[hf.ModelHit] = []  # what the list shows after filtering
        self.fits: dict[str, tuple[Verdict, str]] = {}  # repo id -> (verdict, "Comfortable (12% RAM) · ~14 tok/s")
        self.models: list[downloader.InstalledModel] = []
        self.transfer_repo: str | None = None  # the model being downloaded or verified right now
        self._pinned: str | None = None  # a search result being downloaded: it stays where it is until done
        self._bar: QProgressBar | None = None  # progress widgets of that model's row
        self._progress_text: QLabel | None = None
        self.cancel_btn: QPushButton | None = None
        self.stage_changed.connect(self._on_stage)
        self._workers: list[Worker] = []
        self.cancel_event = threading.Event()

        self.query = QLineEdit(placeholderText=self.tr("Search Hugging Face (OpenVINO text models)…"))
        self.query.addAction(icons.icon("search", theme.MUTED), QLineEdit.ActionPosition.LeadingPosition)
        self.query.returnPressed.connect(self.search)

        self.official = chip(self.tr("Only OpenVINO/"), True)
        self.hide_unknown = chip(self.tr("Hide unknown size"), True)
        self.hide_unknown.toggled.connect(self._render)
        self.max_params = QComboBox()
        for b in hf.PARAM_STEPS:
            self.max_params.addItem(self.tr("up to %1B").replace("%1", f"{b:g}"), b)
        self.max_params.addItem(self.tr("any size"), None)
        comfy = estimate.comfortable_max_params(hw, get_capacity(), hf.PARAM_STEPS)
        self.max_params.setCurrentIndex(self.max_params.findData(comfy))
        self.sort = QComboBox()
        for key, label in (
            ("downloads", self.tr("Downloads")), ("likes", self.tr("Likes")),
            ("trending_score", self.tr("Trending")), ("created_at", self.tr("Newest")),
            ("last_modified", self.tr("Recently updated")),
            ("params_desc", self.tr("Parameters (largest first)")),
            ("params_asc", self.tr("Parameters (smallest first)")),
        ):
            self.sort.addItem(label, key)
        self.official.toggled.connect(self.search)
        self.max_params.currentIndexChanged.connect(self._render)
        self.sort.currentIndexChanged.connect(self._sort_changed)
        filters = QHBoxLayout()
        filters.setSpacing(10)
        filters.addWidget(self.official)
        filters.addWidget(self.hide_unknown)
        filters.addWidget(self.max_params)
        filters.addWidget(self.sort)
        filters.addStretch()
        self.comfort_hint = self.tr("Comfortable on this computer: up to about %1B parameters.").replace("%1", f"{comfy:g}")
        self.max_params.setToolTip(self.comfort_hint)

        self.rows = QVBoxLayout()
        self.rows.setSpacing(10)
        holder = QWidget()
        holder.setObjectName("Plain")
        holder_lay = QVBoxLayout(holder)
        holder_lay.setContentsMargins(0, 0, 6, 0)
        holder_lay.addLayout(self.rows)
        holder_lay.addStretch(1)
        self.scroll = scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(holder)
        self.status = muted_label("", wrap=True)

        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.addWidget(self.query)
        lay.addLayout(filters)
        lay.addWidget(scroll, 1)
        lay.addWidget(self.status)
        self.refresh_installed()
        self.search()

    # --- search -------------------------------------------------------------
    def _run(self, fn, on_done, on_fail=None, on_progress=None) -> Worker:
        w = Worker(fn, self)
        w.done.connect(on_done)
        w.failed.connect(on_fail or self._show_error)
        if on_progress:
            w.progress.connect(on_progress)
        w.finished.connect(lambda: self._workers.remove(w))
        self._workers.append(w)
        w.start()
        return w

    def _show_error(self, msg: str) -> None:
        self.transfer_repo = self._pinned = None
        self.refresh_installed()
        self.status.setText(self.tr("Error: ") + msg)

    def search(self) -> None:
        self.status.setText(self.tr("Searching…"))
        q = self.query.text().strip()
        official, sort = self.official.isChecked(), self.sort.currentData()
        token = self.settings.hf_token
        self._run(lambda _p: hf.search(q, token=token, official_only=official, sort=sort), self._loaded)

    def _loaded(self, hits: list[hf.ModelHit]) -> None:
        self.all_hits = hits
        self._render()

    def _sort_changed(self) -> None:
        if self.sort.currentData() in CLIENT_SORTS:
            self._render()  # the Hub cannot sort by size; reorder what we already have
        else:
            self.search()

    def _render(self) -> None:
        hits = hf.filter_hits(
            self.all_hits, None, self.max_params.currentData(),
            include_unknown=not self.hide_unknown.isChecked())
        key = self.sort.currentData()
        if key in CLIENT_SORTS:
            hits = hf.sort_by_params(hits, descending=key == "params_desc")
        self._fill(hits)

    def _fill(self, hits: list[hf.ModelHit]) -> None:
        self.hits = hits
        self.fits = {}
        cap = self.get_capacity()
        labels = {Verdict.COMFORTABLE: self.tr("Comfortable"), Verdict.TIGHT: self.tr("Tight"),
                  Verdict.TOO_LARGE: self.tr("Too large")}
        for h in hits:
            size = h.est_size_gb
            if size and cap:
                fit = estimate.fit_for(size, cap, self.hw)
                self.fits[h.repo_id] = (
                    fit.verdict, f"{labels[fit.verdict]} ({fit.ram_percent:.0f}% RAM) · ~{fit.tok_s:.0f} tok/s")
        self.status.setText(
            self.tr("%1 of %2 models match the filters. Sizes and speeds are estimates.")
            .replace("%1", str(len(hits))).replace("%2", str(len(self.all_hits))) + " " + self.comfort_hint)
        self._rebuild()

    # --- rows ---------------------------------------------------------------
    def _clear_rows(self) -> None:
        self._bar = self._progress_text = self.cancel_btn = None
        while (item := self.rows.takeAt(0)) is not None:
            if w := item.widget():
                w.setParent(None)
                w.deleteLater()

    def _rebuild(self) -> None:
        # Rebuilding empties the list for a moment, which would throw the scroll position away.
        bar = self.scroll.verticalScrollBar()
        position = bar.value()
        self._clear_rows()
        installed_ids = {m.repo_id for m in self.models}
        hits = [h for h in self.hits if h.repo_id not in installed_ids or h.repo_id == self._pinned]
        shown = installed_ids | {h.repo_id for h in hits}
        if self.transfer_repo and self.transfer_repo not in shown:  # filtered out meanwhile: keep Cancel reachable
            self._add_row(self.transfer_repo, "", lambda: [])
        if self.models:
            self.rows.addWidget(muted_label(self.tr("Installed"), "SectionTitle"))
            for m in self.models:
                if m.repo_id != self._pinned:  # a half-downloaded model would jump to the top of the list
                    self._add_installed(m)
        if hits:
            self.rows.addWidget(muted_label(self.tr("Search results"), "SectionTitle"))
            for h in hits:
                self._add_hit(h)
        QTimer.singleShot(0, lambda: bar.setValue(position))  # after the new rows have been laid out

    def _add_row(self, repo: str, meta_html: str, make_actions) -> None:
        frame = QFrame()
        frame.setObjectName("ModelRow")
        outer = QHBoxLayout(frame)
        outer.setContentsMargins(16, 12, 16, 12)
        outer.setSpacing(14)
        icon = QLabel()
        icon.setObjectName("ModelIcon")
        icon.setFixedSize(42, 42)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo = icons.model_logo(repo)
        if logo is not None:  # a family we know; the tile draws its own outline
            icon.setObjectName("ModelLogo")
            icon.setPixmap(logo)
        else:
            icon.setPixmap(icons.pixmap("models", theme.MUTED, 22))
        outer.addWidget(icon)
        info = QVBoxLayout()
        info.setSpacing(0)
        name = QLabel(repo.split("/")[-1])
        name.setObjectName("Name")
        name.setToolTip(repo)
        info.addWidget(name)
        meta = muted_label(meta_html, "Meta")
        meta.setTextFormat(Qt.TextFormat.RichText)
        meta.setVisible(bool(meta_html))
        info.addWidget(meta)
        outer.addLayout(info, 1)
        if repo == self.transfer_repo:
            self._bar = QProgressBar()
            self._bar.setTextVisible(False)
            self._bar.setRange(0, 0)
            info.addSpacing(8)
            info.addWidget(self._bar)
            self._progress_text = muted_label("")
            self.cancel_btn = QPushButton(self.tr("Cancel"))
            self.cancel_btn.clicked.connect(self.cancel)
            outer.addWidget(self._progress_text)
            outer.addWidget(self.cancel_btn)
        else:
            for w in make_actions():
                outer.addWidget(w)
        self.rows.addWidget(frame)

    def _button(self, text: str, slot, primary: bool = False, icon: str = "") -> QPushButton:
        b = QPushButton(text)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        theme.set_primary(b, primary)
        if icon:
            b.setIcon(icons.icon(icon, theme.BG if primary else theme.INK))
        b.setEnabled(self.transfer_repo is None)
        b.clicked.connect(slot)
        return b

    def _menu_button(self, entries: list[tuple[str, object]]) -> QPushButton:
        b = QPushButton()
        b.setObjectName("IconBtn")
        b.setIcon(icons.icon("more", theme.INK))
        b.setToolTip(self.tr("More"))
        b.setEnabled(self.transfer_repo is None)
        menu = QMenu(b)
        for text, slot in entries:
            menu.addAction(text, slot)
        b.clicked.connect(lambda: menu.exec(b.mapToGlobal(b.rect().bottomLeft())))
        return b

    def _add_hit(self, h: hf.ModelHit) -> None:
        params = f"{h.params_b:g}B" if h.params_b else "?"
        parts = [params, h.quant or "?", f"~{h.est_size_gb:.1f} GB" if h.est_size_gb else "?"]
        text = html.escape(" · ".join(parts))
        if h.repo_id in self.fits:
            verdict, detail = self.fits[h.repo_id]
            text += f' · <span style="color:{VERDICT_COLORS[verdict]}">{html.escape(detail)}</span>'
        text += html.escape(" · " + self.tr("%1 downloads").replace("%1", f"{h.downloads:,}"))
        self._add_row(h.repo_id, text, lambda: [
            self._button(self.tr("Download"), lambda: self.download(h.repo_id), icon="download")])

    def _add_installed(self, m: downloader.InstalledModel) -> None:
        ready = m.status == Status.READY
        size = f"{m.size_bytes / 1024**3:.2f} GB"
        if ready:
            label = self.tr("Ready (selected)") if m.repo_id == self.settings.active_model else self.tr("Ready")
            text = html.escape(f"{size} · {label}")
        else:
            text = html.escape(size + " · ") + (
                f'<span style="color:{theme.BAD}">{html.escape(self.tr("Incomplete or damaged — use Verify / repair"))}</span>')

        def actions() -> list[QWidget]:
            out: list[QWidget] = []
            if ready and self.server_uses(m.repo_id):
                running = QLabel(status_html(theme.OK, self.tr("Running")))
                running.setTextFormat(Qt.TextFormat.RichText)
                out.append(running)
            elif ready:
                use = self._button(self.tr("Use"), lambda: self.use_requested.emit(m.repo_id))
                theme.set_tone(use, "go")
                use.setIcon(icons.icon("play", theme.BG))
                out.append(use)
            else:
                out.append(self._button(self.tr("Verify / repair"), lambda: self.verify(m.repo_id), primary=True))
            entries = [(self.tr("Delete"), lambda: self.delete_installed(m))]
            if ready:
                entries.insert(0, (self.tr("Verify / repair"), lambda: self.verify(m.repo_id)))
            out.append(self._menu_button(entries))
            return out

        self._add_row(m.repo_id, text, actions)

    # --- download -----------------------------------------------------------
    def download(self, repo: str) -> None:
        if self.fits.get(repo, (None,))[0] == Verdict.TOO_LARGE:
            answer = QMessageBox.warning(
                self, self.tr("Chata"),
                self.tr("This model is probably too large for your computer. Download it anyway?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._transfer(repo, verify=False)

    def _transfer(self, repo: str, verify: bool) -> None:
        self.transfer_repo = repo
        in_results = any(h.repo_id == repo for h in self.hits)
        self._pinned = repo if in_results and not any(m.repo_id == repo for m in self.models) else None
        self.cancel_event = threading.Event()
        self._rebuild()
        self.status.setText(self.tr("Checking %1…").replace("%1", repo))

        def job(progress):
            def stage(name: str) -> None:
                self.stage_changed.emit(name, repo)

            return (downloader.fetch(repo, progress, stage, verify=verify, token=self.settings.hf_token,
                                    cancel=self.cancel_event), repo)[1]

        self._run(job, lambda r: self._downloaded(r, select=not verify), self._transfer_failed,
                  self._on_progress)

    def cancel(self) -> None:
        self.cancel_event.set()
        if self.cancel_btn:
            self.cancel_btn.setEnabled(False)
        self.status.setText(self.tr("Cancelling…"))

    def _transfer_failed(self, message: str) -> None:
        cancelled = self.cancel_event.is_set()
        self._show_error(message)
        if cancelled:
            self.status.setText(self.tr("Cancelled. The unfinished model stays listed as incomplete; delete it or download it again."))

    def shutdown(self) -> None:
        """Stop any transfer and wait for the worker threads before the application exits."""
        self.cancel_event.set()
        for worker in list(self._workers):
            worker.wait(3000)

    def _on_stage(self, name: str, repo: str) -> None:
        if self._bar:
            self._bar.setRange(0, 0)
        text = self.tr("Verifying %1…") if name == "verifying" else self.tr("Downloading %1…")
        self.status.setText(text.replace("%1", repo))

    def verify(self, repo: str) -> None:
        self._transfer(repo, verify=True)

    def _on_progress(self, done: int, total: int) -> None:
        if total and self._bar and self._progress_text:
            self._bar.setRange(0, 1000)
            self._bar.setValue(int(done / total * 1000))
            self._progress_text.setText(f"{done / total:.0%} · {done / 1024**3:.1f} / {total / 1024**3:.1f} GB")

    def _downloaded(self, repo: str, select: bool = True) -> None:
        self.transfer_repo = self._pinned = None
        self.status.setText(self.tr("%1 is ready and verified.").replace("%1", repo))
        self.refresh_installed()
        # A running server keeps its model; switching it is a restart, which only "Use" asks for.
        if select and not self.server_uses(self.settings.active_model):
            self.select(repo)

    # --- installed models ---------------------------------------------------
    def refresh_installed(self) -> None:
        self.models = downloader.installed()
        self._rebuild()

    def delete_installed(self, m: downloader.InstalledModel) -> None:
        if self.server_uses(m.repo_id):
            QMessageBox.information(self, self.tr("Chata"), self.tr("Stop the server before deleting the model it is using."))
            return
        answer = QMessageBox.question(
            self, self.tr("Chata"),
            self.tr("Delete %1 (%2 GB) from disk?").replace("%1", m.repo_id).replace("%2", f"{m.size_bytes / 1024**3:.2f}"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        downloader.delete(m.repo_id)
        if self.settings.active_model == m.repo_id:
            self.settings.active_model = ""
            self.settings.save()
            self.model_ready.emit("")
        self.refresh_installed()
        self.status.setText(self.tr("%1 was deleted.").replace("%1", m.repo_id))

    def server_changed(self) -> None:
        """The rows show which model is running, so they follow the server's state."""
        self._rebuild()

    def select(self, repo: str) -> None:
        self.settings.active_model = repo
        self.settings.save()
        self.refresh_installed()
        self.model_ready.emit(repo)
