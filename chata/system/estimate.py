"""Rough capacity estimates. Generation is memory-bound: tokens/s ~ bandwidth / model size."""
from dataclasses import dataclass
from enum import Enum

from chata.system.hardware import HardwareInfo

BYTES_PER_PARAM_INT4 = 0.56  # 4-bit weights plus scales/zero points
OVERHEAD_GB = 1.0  # KV cache and runtime buffers
EFFICIENCY = {"cpu": 0.40, "igpu": 0.45, "gpu": 0.60, "npu": 0.30}
MIN_TOK_S = 3.0  # below this a model is not worth running
MIN_PARAMS_B = 0.5  # smaller than this hardware is considered too weak
IGPU_RAM_SHARE = 0.5  # share of total RAM the iGPU driver may use
CPU_RAM_SHARE = 0.7  # share of available RAM we allow the model to use


class Verdict(Enum):
    COMFORTABLE = "comfortable"
    TIGHT = "tight"
    TOO_LARGE = "too_large"


@dataclass(frozen=True)
class Capacity:
    device_id: str
    device_name: str
    kind: str
    budget_gb: float  # memory available for model + overhead
    max_model_gb: float
    max_params_b: float

    @property
    def usable(self) -> bool:
        return self.max_params_b >= MIN_PARAMS_B


@dataclass(frozen=True)
class Fit:
    verdict: Verdict
    tok_s: float
    ram_percent: float  # share of total RAM taken by the model


def tokens_per_second(model_gb: float, kind: str, bandwidth_gbs: float) -> float:
    return EFFICIENCY.get(kind, 0.4) * bandwidth_gbs / max(model_gb, 0.01)


def capacity_for(hw: HardwareInfo, device_id: str) -> Capacity | None:
    dev = hw.device(device_id)
    if dev is None:
        return None
    if dev.kind in ("igpu", "npu"):
        budget = min(hw.ram_total_gb * IGPU_RAM_SHARE, hw.ram_available_gb * 0.9)
    elif dev.kind == "gpu":
        budget = hw.ram_available_gb * 0.5  # dedicated VRAM size is not probed yet
    else:
        budget = hw.ram_available_gb * CPU_RAM_SHARE
    by_memory = max(budget - OVERHEAD_GB, 0.0)
    by_speed = EFFICIENCY.get(dev.kind, 0.4) * hw.bandwidth_gbs / MIN_TOK_S
    max_gb = min(by_memory, by_speed)
    return Capacity(dev.id, dev.name, dev.kind, budget, max_gb, max_gb / BYTES_PER_PARAM_INT4)


def best_capacity(hw: HardwareInfo) -> Capacity | None:
    """Pick the device that can carry the biggest model (NPU is left out: no LLM tuning here)."""
    options = [
        c
        for d in hw.devices
        if d.kind != "npu" and (c := capacity_for(hw, d.id)) is not None
    ]
    return max(options, key=lambda c: c.max_model_gb, default=None)


def fit_for(model_gb: float, cap: Capacity, hw: HardwareInfo) -> Fit:
    tok_s = tokens_per_second(model_gb, cap.kind, hw.bandwidth_gbs)
    needed = model_gb + OVERHEAD_GB
    if needed > cap.budget_gb or tok_s < MIN_TOK_S:
        verdict = Verdict.TOO_LARGE
    elif needed > cap.budget_gb * 0.75 or tok_s < MIN_TOK_S * 2:
        verdict = Verdict.TIGHT
    else:
        verdict = Verdict.COMFORTABLE
    return Fit(verdict, tok_s, needed / hw.ram_total_gb * 100)


def comfortable_max_params(hw: HardwareInfo, cap: Capacity | None, steps: tuple[float, ...]) -> float:
    """Largest of `steps` (billions of parameters) that runs comfortably in 4-bit; the smallest if none does."""
    if cap is None:
        return steps[0]
    fits = [b for b in steps if fit_for(b * BYTES_PER_PARAM_INT4, cap, hw).verdict == Verdict.COMFORTABLE]
    return max(fits, default=steps[0])
