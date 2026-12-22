from chata.models.families import family, icon_path


def test_family_is_the_start_of_the_name_without_the_organisation():
    assert family("OpenVINO/Qwen3.5-4B-int4-ov") == "qwen"
    assert family("OpenVINO/gemma-3-4b-it-int4-ov") == "gemma"
    assert family("OpenVINO/LFM3-1.7B-int4-ov") == "lfm"
    assert family("OpenVINO/DeepSeek-R1-Distill-Qwen-7B-int4-ov") == "deepseek"
    assert family("Qwen3.5-4B") == "qwen"  # no organisation


def test_aliases_and_longest_prefix():
    assert family("OpenVINO/Mixtral-8x7B-Instruct-v0.1-int4-ov") == "mistral"
    assert family("OpenVINO/TinyLlama-1.1B-Chat-v1.0-int8-ov") == "tinyllama"
    assert family("OpenVINO/gpt-oss-20b-int4-ov") == "gpt-oss"
    assert family("meta-llama/Llama-3.2-3B") == "llama"


def test_prefix_must_end_the_word():
    assert family("someone/Phind-CodeLlama-34B") is None  # starts with "phi", but is not Phi
    assert family("someone/Phi-4-mini-instruct") == "phi"


def test_unknown_family_has_no_icon():
    assert family("OpenVINO/resnet-50-int8") is None
    assert icon_path("OpenVINO/resnet-50-int8") is None


def test_icon_file_exists_for_a_known_family():
    path = icon_path("OpenVINO/Qwen3.5-4B-int4-ov")
    assert path is not None and path.is_file()
