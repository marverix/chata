from types import SimpleNamespace

from chata import server


class FakeLLM:
    def __init__(self, model_dir, device, **kw):
        self.args, self.kw = (model_dir, device), kw

    def generate(self, history, cfg, streamer):
        return ("llm", history, cfg, streamer)


class FakeVLM(FakeLLM):
    def generate(self, history, **kw):  # VLMPipeline's overloads need keyword arguments
        return ("vlm", history, kw)


class Sched:
    pass


def fake_ov(monkeypatch):
    monkeypatch.setattr(server, "ov", SimpleNamespace(LLMPipeline=FakeLLM, VLMPipeline=FakeVLM, SchedulerConfig=Sched))


def test_text_model_uses_llm_pipeline(monkeypatch, tmp_path):
    fake_ov(monkeypatch)
    (tmp_path / "openvino_model.xml").write_text("x")
    pipe = server.create_pipeline(str(tmp_path), "CPU")
    assert type(pipe) is FakeLLM and pipe.kw["scheduler_config"].max_num_batched_tokens == server.PREFILL_CHUNK


def test_vision_language_model_uses_vlm_pipeline_with_chunked_prefill(monkeypatch, tmp_path):
    fake_ov(monkeypatch)
    (tmp_path / "openvino_language_model.xml").write_text("x")
    pipe = server.create_pipeline(str(tmp_path), "GPU")
    assert type(pipe) is FakeVLM and pipe.kw["scheduler_config"].dynamic_split_fuse


def test_pipeline_falls_back_to_plain_when_scheduler_is_refused(monkeypatch, tmp_path):
    class Picky(FakeVLM):
        def __init__(self, model_dir, device, **kw):
            if "scheduler_config" in kw:
                raise RuntimeError("not supported")
            super().__init__(model_dir, device, **kw)

    monkeypatch.setattr(server, "ov", SimpleNamespace(LLMPipeline=FakeLLM, VLMPipeline=Picky, SchedulerConfig=Sched))
    (tmp_path / "openvino_language_model.xml").write_text("x")
    assert "scheduler_config" not in server.create_pipeline(str(tmp_path), "CPU").kw


def test_run_passes_arguments_the_way_each_pipeline_wants_them(monkeypatch):
    fake_ov(monkeypatch)
    streamer = object()
    assert server.run(FakeLLM("d", "CPU"), "h", "cfg", streamer) == ("llm", "h", "cfg", streamer)
    assert server.run(FakeVLM("d", "CPU"), "h", "cfg", streamer) == \
        ("vlm", "h", {"generation_config": "cfg", "streamer": streamer})
    assert server.run(FakeVLM("d", "CPU"), "h", "cfg") == ("vlm", "h", {"generation_config": "cfg"})

