import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from chata.models import downloader
from chata.system import estimate
from chata.ui import server_manager as sm
from chata.system.hardware import HardwareInfo
from chata.core.settings import Settings
from chata.ui.kit import icons, theme
from chata.ui.kit.widgets import Card, muted_label, state_color, status_html


class DashboardPage(QWidget):
    need_model = Signal()
    open_chat = Signal()

    def __init__(self, hw: HardwareInfo, settings: Settings, manager: sm.ServerManager):
        super().__init__()
        self.hw, self.settings, self.manager = hw, settings, manager

        hw_card = Card(self.tr("Your computer"))
        hw_card.add_row(self.tr("Processor"), f"{hw.cpu_name} ({hw.cores} cores)")
        hw_card.add_row(self.tr("Memory"), self.tr("%1 GB (%2 GB free)").replace("%1", f"{hw.ram_total_gb:.0f}").replace("%2", f"{hw.ram_available_gb:.0f}"))
        hw_card.add_row(self.tr("Memory bandwidth"), f"~{hw.bandwidth_gbs:.0f} GB/s")
        self.device_combo = QComboBox()
        for d in hw.devices:
            if d.kind != "npu":
                self.device_combo.addItem(f"{d.name} [{d.id}]", d.id)
        best = estimate.best_capacity(hw)
        wanted = settings.device or (best.device_id if best else "")
        self.device_combo.setCurrentIndex(max(self.device_combo.findData(wanted), 0))
        self.device_combo.currentIndexChanged.connect(self._device_changed)
        hw_card.add_row(self.tr("Run on"), self.device_combo)
        hw_card.body.addStretch(1)

        srv_card = Card(self.tr("Server"))
        self.state_label = srv_card.add_row(self.tr("State"), QLabel())
        self.state_label.setTextFormat(Qt.TextFormat.RichText)
        self.model_label = srv_card.add_row(self.tr("Model"), QLabel())
        self.device_label = srv_card.add_row(self.tr("Device"), QLabel())
        self.address_label = srv_card.add_row(self.tr("Address"), QLabel())
        self.toggle = QPushButton()
        self.toggle.clicked.connect(self._toggle)
        self.chat_btn = QPushButton(self.tr("Open chat"))
        self.chat_btn.clicked.connect(self.open_chat)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addWidget(self.toggle)
        buttons.addWidget(self.chat_btn)
        buttons.addStretch(1)
        srv_card.body.addSpacing(10)
        srv_card.body.addLayout(buttons)
        self.log = muted_label("", wrap=True)
        srv_card.body.addWidget(self.log)
        srv_card.body.addStretch(1)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        cards.addWidget(hw_card, 1)
        cards.addWidget(srv_card, 1)

        est_card = Card(self.tr("Estimate"))
        self.estimate_label = QLabel()
        self.estimate_label.setWordWrap(True)
        est_card.body.addWidget(self.estimate_label)
        est_card.body.addSpacing(10)
        self.fill_label = muted_label("")
        est_card.body.addWidget(self.fill_label)
        est_card.body.addSpacing(6)
        self.fill_bar = QProgressBar()
        self.fill_bar.setRange(0, 1000)
        self.fill_bar.setTextVisible(False)
        est_card.body.addWidget(self.fill_bar)

        lay = QVBoxLayout(self)
        lay.setSpacing(14)
        lay.addLayout(cards)
        lay.addWidget(est_card)
        lay.addStretch()

        manager.state_changed.connect(self.refresh)
        self._device_changed()
        self.refresh()

    def capacity(self) -> estimate.Capacity | None:
        return estimate.capacity_for(self.hw, self.device_combo.currentData())

    def _device_changed(self) -> None:
        self.settings.device = self.device_combo.currentData() or ""
        self.settings.save()
        self._update_estimate()
        if hasattr(self, "device_label"):
            self.refresh()

    def _update_estimate(self) -> None:
        cap = self.capacity()
        if cap is None:
            return
        # Generation keeps the memory bus busy, so the machine will feel it.
        self.estimate_label.setText(
            self.tr("Up to ~%1B parameters (about %2 GB in 4-bit). While answering, it will saturate the "
                    "%3 and use up to %4 GB of memory.")
            .replace("%1", f"{cap.max_params_b:.0f}")
            .replace("%2", f"{cap.max_model_gb:.1f}")
            .replace("%3", self.tr("GPU") if cap.kind in ("igpu", "gpu") else self.tr("CPU"))
            .replace("%4", f"{cap.budget_gb:.0f}")
        )
        # How much of the budget the selected model takes, when it is installed.
        size = next((m.size_bytes for m in downloader.installed() if m.repo_id == self.settings.active_model), 0)
        gb = size / 1024**3
        self.fill_bar.setVisible(gb > 0)
        self.fill_label.setVisible(gb > 0)
        if gb > 0:
            self.fill_bar.setValue(min(1000, int(gb / cap.budget_gb * 1000)))
            self.fill_label.setText(
                self.tr("Selected model: %1 of %2 GB").replace("%1", f"{gb:.1f}").replace("%2", f"{cap.budget_gb:.0f}"))

    def _toggle(self) -> None:
        if self.manager.state in (sm.RUNNING, sm.STARTING):
            self.manager.stop()
            return
        path = downloader.local_dir(self.settings.active_model) if self.settings.active_model else None
        if path is None or not downloader.is_ready(path):
            self.need_model.emit()
            return
        st = self.settings
        self.manager.start(path, st.active_model.split("/")[-1], self.device_combo.currentData(),
                           st.port if st.port_mode == "fixed" else None, st.listen_on_network)

    def refresh(self, *_) -> None:
        names = {
            sm.RUNNING: self.tr("Running"), sm.STARTING: self.tr("Starting…"),
            sm.FAILED: self.tr("Failed"), sm.STOPPED: self.tr("Stopped"),
        }
        state = self.manager.state
        self.state_label.setText(status_html(state_color(state), names[state], filled=state != sm.STOPPED))
        self.model_label.setText(html.escape(self.settings.active_model or self.tr("no model selected")))
        self.device_label.setText(self.device_combo.currentData() or "—")
        address = self.manager.base_url if state == sm.RUNNING else "—"
        if state == sm.RUNNING and self.manager.on_network:
            address += "\n" + self.tr("Also open to your network")
        self.address_label.setText(address)
        busy = state in (sm.RUNNING, sm.STARTING)
        theme.set_tone(self.toggle, "stop" if busy else "go")
        theme.set_primary(self.chat_btn, state == sm.RUNNING)
        self.chat_btn.setIcon(icons.icon("chat", theme.BG if state == sm.RUNNING else theme.INK))
        self.toggle.setIcon(icons.icon("close" if busy else "play", theme.BG))
        self.toggle.setText(self.tr("Stop server") if busy else self.tr("Start server"))
        self.log.setText(self.manager.last_output[-600:] if state == sm.FAILED else "")
        self.log.setVisible(state == sm.FAILED)
        self._update_estimate()
