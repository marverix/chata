import subprocess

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


def test_cpu_identity_starts_no_process(monkeypatch):
    # In a frozen build any child started from here re-runs the whole app.
    def boom(*a, **k):
        raise AssertionError("detection must not start a process")

    monkeypatch.setattr(subprocess, "Popen", boom)
    import multiprocessing

    monkeypatch.setattr(multiprocessing, "Process", boom)
    brand, vendor = hardware.cpu_identity()
    assert isinstance(brand, str) and isinstance(vendor, str)

