"""Hardware detection and which platforms Chata runs on.

OpenVINO GenAI has wheels for x86-64 Linux and Windows, ARM64 Linux and Apple silicon; not for Windows on
ARM. Of the x86-64 machines only Intel ones are supported, and Intel Macs are not.
"""
import platform
import time
from dataclasses import dataclass

import psutil

GB = 1024**3
ARM64 = ("arm64", "aarch64")
X86_64 = ("x86_64", "amd64")

# Why a platform cannot run Chata (see `HardwareInfo.unsupported_platform`)
UNSUPPORTED_OS = "os"
INTEL_MAC = "intel_mac"
WINDOWS_ARM = "windows_arm"
UNSUPPORTED_ARCH = "arch"
NEEDS_INTEL = "needs_intel"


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
    arch: str = "x86_64"  # what `platform.machine()` says

    @property
    def is_intel(self) -> bool:
        return "intel" in self.vendor.lower()

    @property
    def unsupported_platform(self) -> str | None:
        """One of the reason codes above, or None if Chata runs here."""
        if self.os_name not in ("Linux", "Windows", "Darwin"):
            return UNSUPPORTED_OS
        arch = self.arch.lower()
        if arch in ARM64:
            return WINDOWS_ARM if self.os_name == "Windows" else None
        if self.os_name == "Darwin":
            return INTEL_MAC
        if arch not in X86_64:
            return UNSUPPORTED_ARCH
        return None if self.is_intel else NEEDS_INTEL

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


def parse_proc_cpuinfo(text: str) -> tuple[str, str]:
    """(brand, vendor) from the text of /proc/cpuinfo (first processor block)."""
    brand = vendor = ""
    for line in text.splitlines():
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if key == "model name" and not brand:
            brand = value
        elif key == "vendor_id" and not vendor:
            vendor = value
        if brand and vendor:
            break
    return brand, vendor


def _mac_brand() -> str:
    """`sysctl machdep.cpu.brand_string` ("Apple M3"), asked through libc so no process is started."""
    import ctypes

    libc = ctypes.CDLL("/usr/lib/libSystem.dylib")
    name, size = b"machdep.cpu.brand_string", ctypes.c_size_t(0)
    if libc.sysctlbyname(name, None, ctypes.byref(size), None, 0) != 0:
        return ""
    buffer = ctypes.create_string_buffer(size.value)
    if libc.sysctlbyname(name, buffer, ctypes.byref(size), None, 0) != 0:
        return ""
    return buffer.value.decode(errors="replace").strip()


def _board_model() -> str:
    """ARM Linux has no "model name" in /proc/cpuinfo; boards name themselves in the device tree."""
    try:
        with open("/proc/device-tree/model", encoding="utf-8", errors="replace") as f:
            return f.read().strip("\0 \n")
    except OSError:
        return ""


def cpu_identity() -> tuple[str, str]:
    """(brand, vendor) read straight from the OS.

    Deliberately not `py-cpuinfo`: it starts `sys.executable` as a child and uses `multiprocessing`, and
    in a frozen build `sys.executable` is Chata itself, so every "child" opened a new window that ran
    detection again (a fork bomb). Nothing here may start a process.
    """
    try:
        if platform.system() == "Linux":
            with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as f:
                brand, vendor = parse_proc_cpuinfo(f.read())
            if not brand and platform.machine().lower() in ARM64:
                brand = _board_model() or "ARM64 processor"
            return brand, vendor
        if platform.system() == "Darwin":
            brand = _mac_brand()
            return brand, "Apple" if brand.startswith("Apple") else ""
        if platform.system() == "Windows":
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            ) as key:
                brand = winreg.QueryValueEx(key, "ProcessorNameString")[0]
                vendor = winreg.QueryValueEx(key, "VendorIdentifier")[0]
                return str(brand).strip(), str(vendor).strip()
    except (OSError, ImportError, AttributeError):
        pass
    return platform.machine(), ""  # not platform.processor(): it starts `uname` as a child


def detect() -> HardwareInfo:
    brand, vendor = cpu_identity()
    vm = psutil.virtual_memory()
    return HardwareInfo(
        os_name=platform.system(),
        cpu_name=brand or platform.machine() or "unknown",
        vendor=vendor,
        cores=psutil.cpu_count(logical=False) or psutil.cpu_count() or 1,
        ram_total_gb=vm.total / GB,
        ram_available_gb=vm.available / GB,
        bandwidth_gbs=measure_bandwidth_gbs(),
        devices=_openvino_devices(),
        arch=platform.machine(),
    )

if __name__ == "__main__":  # smoke test of a frozen build: `chata --chata-module chata.system.hardware`
    print(detect())
