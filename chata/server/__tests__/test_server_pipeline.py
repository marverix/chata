from types import SimpleNamespace

from chata.server import api as server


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


class Cfg:
    def __init__(self, do_sample=False):
        self.do_sample, self.temperature, self.top_p, self.top_k, self.presence_penalty = do_sample, 1.0, 1.0, 0, 0.0


def test_greedy_config_gets_the_recommended_sampling():
    cfg = Cfg()
    assert server.apply_default_sampling(cfg, thinking=True)
    assert (cfg.do_sample, cfg.temperature, cfg.top_p, cfg.top_k, cfg.presence_penalty) == (True, 1.0, 0.95, 20, 1.5)
    plain = Cfg()
    server.apply_default_sampling(plain, thinking=False)
    assert (plain.temperature, plain.top_p) == (0.7, 0.8)


def test_a_model_that_already_samples_is_left_alone():
    cfg = Cfg(do_sample=True)
    cfg.temperature = 0.1  # e.g. LFM3's own setting
    assert not server.apply_default_sampling(cfg, thinking=True)
    assert cfg.temperature == 0.1 and cfg.presence_penalty == 0.0


def test_repetition_is_reported_as_length_with_the_real_reason():
    import json

    event = json.loads(server.chunk("c", "m", {}, server.REPETITION)[len("data: "):])["choices"][0]
    assert event["finish_reason"] == "length" and event["chata_stop"] == "repetition"
    normal = json.loads(server.chunk("c", "m", {}, "length")[len("data: "):])["choices"][0]
    assert normal["finish_reason"] == "length" and "chata_stop" not in normal
