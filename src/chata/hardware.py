"""Hardware detection. Chata supports Intel platforms only (OpenVINO)."""
import platform
import time
from dataclasses import dataclass

import psutil

GB = 1024**3


@dataclass(frozen=True)
class AccelDevice:
    id: str  # OpenVINO device name: "CPU", "GPU", "NPU"
    name: str
    kind: str  # "cpu" | "igpu" | "gpu" | "npu"


@dataclass(frozen=True)
class HardwareInfo:
    os_name: str  # "Linux" | "Windows" | "Darwin"
    cpu_name: str
    vendor: str
    cores: int
    ram_total_gb: float
    ram_available_gb: float
    bandwidth_gbs: float  # measured memory copy bandwidth
    devices: tuple[AccelDevice, ...]

    @property
    def is_intel(self) -> bool:
        return "intel" in self.vendor.lower()

    @property
    def is_supported_os(self) -> bool:
        return self.os_name in ("Linux", "Windows")

    def device(self, device_id: str) -> AccelDevice | None:
        return next((d for d in self.devices if d.id == device_id), None)


def measure_bandwidth_gbs(size_mb: int = 256, rounds: int = 4) -> float:
    """Rough memory bandwidth: best of a few large array copies (read + write)."""
    import numpy as np

    src = np.ones(size_mb * 1024 * 1024 // 4, dtype=np.float32)
    dst = np.empty_like(src)
    best = 0.0
    for _ in range(rounds):
        t0 = time.perf_counter()
        np.copyto(dst, src)
        dt = time.perf_counter() - t0
        best = max(best, 2 * src.nbytes / dt / 1e9)
    return best


def _openvino_devices() -> tuple[AccelDevice, ...]:
    try:
        import openvino as ov

        core = ov.Core()
        found = []
        for dev in core.available_devices:
            try:
                name = str(core.get_property(dev, "FULL_DEVICE_NAME"))
            except Exception:
                name = dev
            base = dev.split(".")[0]
            if base == "CPU":
                kind = "cpu"
            elif base == "NPU":
                kind = "npu"
            else:
                try:
                    integrated = "INTEGRATED" in str(core.get_property(dev, "DEVICE_TYPE")).upper()
                except Exception:
                    integrated = False
                kind = "igpu" if integrated else "gpu"
            found.append(AccelDevice(dev, name, kind))
        return tuple(found)
    except Exception:
        return ()


def detect() -> HardwareInfo:
    import cpuinfo

    info = cpuinfo.get_cpu_info()
    vm = psutil.virtual_memory()
    return HardwareInfo(
        os_name=platform.system(),
        cpu_name=info.get("brand_raw") or platform.processor() or "unknown",
        vendor=info.get("vendor_id_raw") or "",
        cores=psutil.cpu_count(logical=False) or psutil.cpu_count() or 1,
        ram_total_gb=vm.total / GB,
        ram_available_gb=vm.available / GB,
        bandwidth_gbs=measure_bandwidth_gbs(),
        devices=_openvino_devices(),
    )
