from types import SimpleNamespace

from chata.models import hf


class FakeApi:
    """Records the calls and answers per pipeline tag, as the Hub does."""

    calls: list[dict] = []
    by_tag = {
        "text-generation": [
            SimpleNamespace(id="OpenVINO/Phi-4-int4-ov", downloads=500, likes=3, created_at=5),
            SimpleNamespace(id="OpenVINO/Old-1B-int4-ov", downloads=10, likes=1, created_at=1),
        ],
        "image-text-to-text": [
            SimpleNamespace(id="OpenVINO/Qwen3.5-4B-int4-ov", downloads=1400, likes=5, created_at=9),
            SimpleNamespace(id="OpenVINO/Phi-4-int4-ov", downloads=500, likes=3, created_at=5),  # duplicate
        ],
    }

    def __init__(self, token=None):
        pass

    def list_models(self, **kw):
        FakeApi.calls.append(kw)
        return iter(self.by_tag[kw["pipeline_tag"]])


def test_vision_language_models_are_included_and_merged(monkeypatch):
    FakeApi.calls = []
    monkeypatch.setattr(hf, "HfApi", FakeApi)
    hits = hf.search("qwen")
    assert {c["pipeline_tag"] for c in FakeApi.calls} == {"text-generation", "image-text-to-text"}
    assert [h.repo_id.split("/")[1] for h in hits] == ["Qwen3.5-4B-int4-ov", "Phi-4-int4-ov", "Old-1B-int4-ov"]
    assert hits[0].params_b == 4.0 and hits[0].quant == "int4"


def test_merge_follows_the_requested_sort_and_limit(monkeypatch):
    monkeypatch.setattr(hf, "HfApi", FakeApi)
    hits = hf.search("", sort="created_at", limit=2)
    assert [h.repo_id.split("/")[1] for h in hits] == ["Qwen3.5-4B-int4-ov", "Phi-4-int4-ov"]
    assert "createdAt" in FakeApi.calls[-1]["expand"]
