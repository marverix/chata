from chata.models import layout


def touch(folder, *names):
    for n in names:
        (folder / n).write_text("x")
    return folder


def test_text_model(tmp_path):
    touch(tmp_path, "openvino_model.xml")
    assert layout.has_weights(tmp_path) and not layout.is_vlm(tmp_path)


def test_vision_language_model_has_only_the_language_part(tmp_path):
    touch(tmp_path, "openvino_language_model.xml", "openvino_text_embeddings_model.xml",
          "openvino_vision_embeddings_model.xml")
    assert layout.has_weights(tmp_path) and layout.is_vlm(tmp_path)


def test_neither(tmp_path):
    touch(tmp_path, "config.json")
    assert not layout.has_weights(tmp_path) and not layout.is_vlm(tmp_path)


def test_both_files_means_a_text_model(tmp_path):
    touch(tmp_path, "openvino_model.xml", "openvino_language_model.xml")
    assert not layout.is_vlm(tmp_path)
