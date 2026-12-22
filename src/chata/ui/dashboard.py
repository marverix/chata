import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from chata import downloader, estimate
from chata import server_manager as sm
from chata.hardware import HardwareInfo
from chata.settings import Settings
from chata.ui import theme


class DashboardPage(QWidget):
    need_model = Signal()

    def __init__(self, hw: HardwareInfo, settings: Settings, manager: sm.ServerManager):
        super().__init__()
        self.hw, self.settings, self.manager = hw, settings, manager

        hw_box = QGroupBox(self.tr("Your computer"))
        form = QFormLayout(hw_box)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.addRow(self.tr("Processor"), QLabel(f"{hw.cpu_name} ({hw.cores} cores)"))
        form.addRow(self.tr("Memory"), QLabel(self.tr("%1 GB (%2 GB free)").replace("%1", f"{hw.ram_total_gb:.0f}").replace("%2", f"{hw.ram_available_gb:.0f}")))
        form.addRow(self.tr("Memory bandwidth"), QLabel(f"~{hw.bandwidth_gbs:.0f} GB/s"))
        self.device_combo = QComboBox()
        for d in hw.devices:
            if d.kind != "npu":
                self.device_combo.addItem(f"{d.name} [{d.id}]", d.id)
        best = estimate.best_capacity(hw)
        wanted = settings.device or (best.device_id if best else "")
        self.device_combo.setCurrentIndex(max(self.device_combo.findData(wanted), 0))
        self.device_combo.currentIndexChanged.connect(self._device_changed)
        form.addRow(self.tr("Run on"), self.device_combo)
        self.estimate_label = QLabel()
        self.estimate_label.setWordWrap(True)
        form.addRow(self.tr("Estimate"), self.estimate_label)

        srv_box = QGroupBox(self.tr("Server"))
        row = QHBoxLayout(srv_box)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.RichText)
        self.toggle = QPushButton()
        self.toggle.clicked.connect(self._toggle)
        row.addWidget(self.status, 1)
        row.addWidget(self.toggle)
        self.log = QLabel()
        self.log.setWordWrap(True)

        lay = QVBoxLayout(self)
        lay.addWidget(hw_box)
        lay.addWidget(srv_box)
        lay.addWidget(self.log)
        lay.addStretch()

        manager.state_changed.connect(self.refresh)
        self._device_changed()
        self.refresh()

    def capacity(self) -> estimate.Capacity | None:
        return estimate.capacity_for(self.hw, self.device_combo.currentData())

    def _device_changed(self) -> None:
        self.settings.device = self.device_combo.currentData() or ""
        self.settings.save()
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

    def _toggle(self) -> None:
        if self.manager.state in (sm.RUNNING, sm.STARTING):
            self.manager.stop()
            return
        path = downloader.local_dir(self.settings.active_model) if self.settings.active_model else None
        if path is None or not downloader.is_ready(path):
            self.need_model.emit()
            return
        self.manager.start(path, self.settings.active_model.split("/")[-1], self.device_combo.currentData(), self.settings.port)

    def refresh(self, *_) -> None:
        names = {
            sm.RUNNING: self.tr("Running"), sm.STARTING: self.tr("Starting…"),
            sm.FAILED: self.tr("Failed"), sm.STOPPED: self.tr("Stopped"),
        }
        model = self.settings.active_model or self.tr("no model selected")
        color = {sm.RUNNING: theme.OK, sm.STARTING: theme.WARN, sm.FAILED: theme.BAD}.get(self.manager.state, theme.MUTED)
        text = f'<span style="color:{color}">&#9679;</span>&nbsp; {html.escape(names[self.manager.state])} — {html.escape(model)}'
        if self.manager.state == sm.RUNNING:
            text += f" — {html.escape(self.manager.base_url)}"
        self.status.setText(text)
        busy = self.manager.state in (sm.RUNNING, sm.STARTING)
        theme.set_primary(self.toggle, not busy)
        self.toggle.setText(self.tr("Stop server") if busy else self.tr("Start server"))
        self.log.setText(self.manager.last_output[-600:] if self.manager.state == sm.FAILED else "")
