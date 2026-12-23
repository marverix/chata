import subprocess

import pytest

from chata.system import hardware

SAMPLE = """processor\t: 0
vendor_id\t: GenuineIntel
model name\t: 13th Gen Intel(R) Core(TM) i7-1355U
processor\t: 1
vendor_id\t: GenuineIntel
model name\t: second block is ignored
"""


def test_parse_proc_cpuinfo():
    assert hardware.parse_proc_cpuinfo(SAMPLE) == ("13th Gen Intel(R) Core(TM) i7-1355U", "GenuineIntel")


def test_parse_proc_cpuinfo_empty():
    assert hardware.parse_proc_cpuinfo("") == ("", "")


def hardware_info(os_name, arch, vendor):
    return hardware.HardwareInfo(os_name, "cpu", vendor, 8, 16.0, 8.0, 50.0, (), arch)


@pytest.mark.parametrize("os_name, arch, vendor, reason", [
    ("Linux", "x86_64", "GenuineIntel", None),
    ("Windows", "AMD64", "GenuineIntel", None),
    ("Darwin", "arm64", "Apple", None),
    ("Linux", "aarch64", "", None),
    ("Linux", "x86_64", "AuthenticAMD", hardware.NEEDS_INTEL),
    ("Darwin", "x86_64", "", hardware.INTEL_MAC),
    ("Windows", "ARM64", "Qualcomm", hardware.WINDOWS_ARM),
    ("Linux", "riscv64", "", hardware.UNSUPPORTED_ARCH),
    ("FreeBSD", "amd64", "GenuineIntel", hardware.UNSUPPORTED_OS),
])
def test_supported_platforms(os_name, arch, vendor, reason):
    assert hardware_info(os_name, arch, vendor).unsupported_platform == reason


def test_cpu_identity_starts_no_process(monkeypatch):
    # In a frozen build any child started from here re-runs the whole app.
    def boom(*a, **k):
        raise AssertionError("detection must not start a process")

    monkeypatch.setattr(subprocess, "Popen", boom)
    import multiprocessing

    monkeypatch.setattr(multiprocessing, "Process", boom)
    brand, vendor = hardware.cpu_identity()
    assert isinstance(brand, str) and isinstance(vendor, str)

