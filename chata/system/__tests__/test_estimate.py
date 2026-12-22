from chata.system import estimate
from chata.models import hf
from chata.system.estimate import Verdict
from chata.system.hardware import AccelDevice, HardwareInfo


def make_hw(ram=32.0, avail=24.0, bw=60.0, vendor="GenuineIntel"):
    return HardwareInfo("Linux", "Test CPU", vendor, 8, ram, avail, bw,
                        (AccelDevice("CPU", "cpu", "cpu"), AccelDevice("GPU", "Iris Xe", "igpu")))


def test_non_intel_is_flagged():
    assert not make_hw(vendor="AuthenticAMD").is_intel
    assert make_hw().is_intel


def test_best_capacity_prefers_larger_budget():
    cap = estimate.best_capacity(make_hw())
    assert cap is not None and cap.usable
    assert 5 < cap.max_params_b < 20  # an i7-class laptop: roughly 7-14B


def test_weak_machine_is_unusable():
    cap = estimate.best_capacity(make_hw(ram=2.0, avail=1.0, bw=10.0))
    assert cap is None or not cap.usable


def test_fit_verdicts():
    hw = make_hw()
    cap = estimate.best_capacity(hw)
    assert estimate.fit_for(1.0, cap, hw).verdict == Verdict.COMFORTABLE
    assert estimate.fit_for(40.0, cap, hw).verdict == Verdict.TOO_LARGE


def test_parse_name():
    assert hf.parse_name("OpenVINO/Qwen2.5-1.5B-Instruct-int4-ov") == (1.5, "int4")
    assert hf.parse_name("OpenVINO/Qwen3-Coder-30B-A3B-Instruct-int4-ov") == (30.0, "int4")
    assert hf.parse_name("x/some-model") == (None, None)
