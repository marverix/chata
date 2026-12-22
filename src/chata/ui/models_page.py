import threading

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from chata import downloader, estimate, hf
from chata.downloader import Status
from chata.estimate import Verdict
from chata.hardware import HardwareInfo
from chata.settings import Settings
from chata.ui import theme
from chata.ui.workers import Worker

COL_MODEL, COL_SIZE, COL_FIT, COL_SPEED, COL_DOWNLOADS = range(5)
CLIENT_SORTS = ("params_desc", "params_asc")  # orderings the Hub cannot do for us
VERDICT_COLORS = {Verdict.COMFORTABLE: theme.OK, Verdict.TIGHT: theme.WARN, Verdict.TOO_LARGE: theme.BAD}


class ModelsPage(QWidget):
    model_ready = Signal(str)  # repo id of a model that is downloaded and selected
    stage_changed = Signal(str, str)  # (stage, repo id), emitted from the worker thread

    def __init__(self, hw: HardwareInfo, settings: Settings, get_capacity, server_uses):
        super().__init__()
        self.hw, self.settings, self.get_capacity = hw, settings, get_capacity
        self.server_uses = server_uses  # server_uses(repo_id) -> True while the server runs this model
        self.all_hits: list[hf.ModelHit] = []  # everything the last search returned
        self.hits: list[hf.ModelHit] = []  # what the table shows after filtering
        self.verdicts: dict[int, Verdict] = {}
        self.models: list[downloader.InstalledModel] = []
        self.stage_changed.connect(self._on_stage)
        self._workers: list[Worker] = []

        self.query = QLineEdit(placeholderText=self.tr("Search Hugging Face (OpenVINO text models)…"))
        self.query.returnPressed.connect(self.search)
        self.search_btn = QPushButton(self.tr("Search"))
        self.search_btn.clicked.connect(self.search)
        top = QHBoxLayout()
        top.addWidget(self.query, 1)
        top.addWidget(self.search_btn)

        self.official = QCheckBox(self.tr("Only OpenVINO/"))
        self.official.setChecked(True)
        self.hide_unknown = QCheckBox(self.tr("Hide unknown size"))
        self.hide_unknown.setChecked(True)
        self.hide_unknown.toggled.connect(self._render)
        self.min_params = QComboBox()
        self.max_params = QComboBox()
        self.min_params.addItem(self.tr("any"), None)
        for b in hf.PARAM_STEPS:
            self.min_params.addItem(f"{b:g}B", b)
            self.max_params.addItem(f"{b:g}B", b)
        self.max_params.addItem(self.tr("any"), None)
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
        self.min_params.currentIndexChanged.connect(self._render)
        self.max_params.currentIndexChanged.connect(self._render)
        self.sort.currentIndexChanged.connect(self._sort_changed)
        filters = QHBoxLayout()
        filters.addWidget(self.official)
        filters.addWidget(self.hide_unknown)
        filters.addSpacing(12)
        filters.addWidget(QLabel(self.tr("Parameters")))
        filters.addWidget(self.min_params)
        filters.addWidget(QLabel(self.tr("to")))
        filters.addWidget(self.max_params)
        filters.addSpacing(12)
        filters.addWidget(QLabel(self.tr("Sort by")))
        filters.addWidget(self.sort)
        filters.addStretch()
        self.comfort_hint = QLabel(
            self.tr("Comfortable on this computer: up to about %1B parameters.").replace("%1", f"{comfy:g}"))

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([
            self.tr("Model"), self.tr("Size"), self.tr("Fit"), self.tr("Speed"),
            self.tr("Downloads"),
        ])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(COL_MODEL, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._selection_changed)

        self.download_btn = QPushButton(self.tr("Download and use"))
        theme.set_primary(self.download_btn, True)
        self.download_btn.setEnabled(False)
        self.download_btn.clicked.connect(self.download)
        self.progress = QProgressBar()
        self.progress.hide()
        self.cancel_btn = QPushButton(self.tr("Cancel"))
        self.cancel_btn.hide()
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_event = threading.Event()
        progress_row = QHBoxLayout()
        progress_row.addWidget(self.progress, 1)
        progress_row.addWidget(self.cancel_btn)
        self.status = QLabel()
        self.status.setWordWrap(True)

        self.library = QTableWidget(0, 3)
        self.library.setHorizontalHeaderLabels([self.tr("Installed model"), self.tr("On disk"), self.tr("Status")])
        self.library.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.library.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.library.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.library.verticalHeader().hide()
        self.library.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.library.setMaximumHeight(150)
        self.library.itemSelectionChanged.connect(self._library_selection)
        self.use_btn = QPushButton(self.tr("Use"))
        self.use_btn.clicked.connect(self._use_installed)
        self.verify_btn = QPushButton(self.tr("Verify / repair"))
        self.verify_btn.clicked.connect(self.verify)
        self.delete_btn = QPushButton(self.tr("Delete"))
        self.delete_btn.clicked.connect(self.delete_installed)
        actions = QHBoxLayout()
        actions.addWidget(self.download_btn)
        actions.addStretch()
        actions.addWidget(self.use_btn)
        actions.addWidget(self.verify_btn)
        actions.addWidget(self.delete_btn)

        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addLayout(filters)
        lay.addWidget(self.comfort_hint)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.library)
        lay.addLayout(actions)
        lay.addLayout(progress_row)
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
        self.progress.hide()
        self.cancel_btn.hide()
        self.search_btn.setEnabled(True)
        self.download_btn.setEnabled(bool(self.table.selectedItems()))
        self.refresh_installed()
        self.status.setText(self.tr("Error: ") + msg)

    def search(self) -> None:
        self.search_btn.setEnabled(False)
        self.status.setText(self.tr("Searching…"))
        q = self.query.text().strip()
        official, sort = self.official.isChecked(), self.sort.currentData()
        token = self.settings.hf_token
        self._run(lambda _p: hf.search(q, token=token, official_only=official, sort=sort), self._loaded)

    def _loaded(self, hits: list[hf.ModelHit]) -> None:
        self.search_btn.setEnabled(True)
        self.all_hits = hits
        self._render()

    def _sort_changed(self) -> None:
        if self.sort.currentData() in CLIENT_SORTS:
            self._render()  # the Hub cannot sort by size; reorder what we already have
        else:
            self.search()

    def _render(self) -> None:
        hits = hf.filter_hits(
            self.all_hits, self.min_params.currentData(), self.max_params.currentData(),
            include_unknown=not self.hide_unknown.isChecked())
        key = self.sort.currentData()
        if key in CLIENT_SORTS:
            hits = hf.sort_by_params(hits, descending=key == "params_desc")
        self._fill(hits)

    def _fill(self, hits: list[hf.ModelHit]) -> None:
        self.hits = hits
        self.verdicts = {}
        cap = self.get_capacity()
        self.table.setRowCount(len(hits))
        for row, h in enumerate(hits):
            size = h.est_size_gb
            cells = {COL_MODEL: h.repo_id, COL_DOWNLOADS: f"{h.downloads:,}"}
            cells[COL_SIZE] = f"~{size:.1f} GB" if size else "?"
            if size and cap:
                fit = estimate.fit_for(size, cap, self.hw)
                self.verdicts[row] = fit.verdict
                labels = {Verdict.COMFORTABLE: self.tr("Comfortable"), Verdict.TIGHT: self.tr("Tight"),
                          Verdict.TOO_LARGE: self.tr("Too large")}
                cells[COL_FIT] = f"{labels[fit.verdict]} ({fit.ram_percent:.0f}% RAM)"
                cells[COL_SPEED] = f"~{fit.tok_s:.0f} tok/s"
            else:
                cells[COL_FIT] = cells[COL_SPEED] = "?"
            for col, text in cells.items():
                item = QTableWidgetItem(text)
                if col == COL_FIT and size and cap:
                    item.setForeground(QColor(VERDICT_COLORS[fit.verdict]))
                self.table.setItem(row, col, item)
        self.status.setText(
            self.tr("%1 of %2 models match the filters. Sizes and speeds are estimates.")
            .replace("%1", str(len(hits))).replace("%2", str(len(self.all_hits))))

    # --- download -----------------------------------------------------------
    def _selection_changed(self) -> None:
        self.download_btn.setEnabled(bool(self.table.selectedItems()))

    def download(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        repo = self.hits[row].repo_id
        if self.verdicts.get(row) == Verdict.TOO_LARGE:
            answer = QMessageBox.warning(
                self, self.tr("Chata"),
                self.tr("This model is probably too large for your computer. Download it anyway?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._transfer(repo, verify=False)

    def _transfer(self, repo: str, verify: bool) -> None:
        self.download_btn.setEnabled(False)
        self.verify_btn.setEnabled(False)
        self.delete_btn.setEnabled(False)
        self.cancel_event = threading.Event()
        self.progress.setRange(0, 0)
        self.progress.setFormat("")
        self.progress.show()
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.show()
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
        self.progress.setRange(0, 0)
        text = self.tr("Verifying %1…") if name == "verifying" else self.tr("Downloading %1…")
        self.status.setText(text.replace("%1", repo))

    def verify(self) -> None:
        model = self._selected_installed()
        if model:
            self._transfer(model.repo_id, verify=True)

    def _on_progress(self, done: int, total: int) -> None:
        if total:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(done / total * 1000))
            self.progress.setFormat(f"{done / 1024**3:.2f} / {total / 1024**3:.2f} GB (%p%)")

    def _downloaded(self, repo: str, select: bool = True) -> None:
        self.progress.hide()
        self.cancel_btn.hide()
        self.download_btn.setEnabled(bool(self.table.selectedItems()))
        self.status.setText(self.tr("%1 is ready and verified.").replace("%1", repo))
        self.refresh_installed()
        if select:
            self._select(repo)

    # --- installed models ---------------------------------------------------
    def refresh_installed(self) -> None:
        self.models = downloader.installed()
        self.library.setRowCount(len(self.models))
        for row, m in enumerate(self.models):
            ready = m.status == Status.READY
            label = self.tr("Ready") if ready else self.tr("Incomplete or damaged — use Verify / repair")
            if ready and m.repo_id == self.settings.active_model:
                label = self.tr("Ready (selected)")
            cells = (m.repo_id, f"{m.size_bytes / 1024**3:.2f} GB", label)
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if col == 2:
                    item.setForeground(QColor(theme.OK if ready else theme.BAD))
                self.library.setItem(row, col, item)
        self._library_selection()

    def _selected_installed(self) -> downloader.InstalledModel | None:
        row = self.library.currentRow()
        return self.models[row] if 0 <= row < len(self.models) else None

    def _library_selection(self) -> None:
        m = self._selected_installed()
        self.use_btn.setEnabled(m is not None and m.status == Status.READY)
        self.verify_btn.setEnabled(m is not None)
        self.delete_btn.setEnabled(m is not None)

    def _use_installed(self) -> None:
        if (m := self._selected_installed()) and m.status == Status.READY:
            self._select(m.repo_id)

    def delete_installed(self) -> None:
        m = self._selected_installed()
        if m is None:
            return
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

    def _select(self, repo: str) -> None:
        self.settings.active_model = repo
        self.settings.save()
        self.refresh_installed()
        self.model_ready.emit(repo)
