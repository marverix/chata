"""Which kind of OpenVINO model a folder holds. Pure logic (no Qt, no OpenVINO), shared by downloader and server.

A plain text model has `openvino_model.xml` and is loaded with `LLMPipeline`. A vision-language model
(Qwen3.5, Qwen3-VL, Gemma 3/4 ...) is exported as separate parts, `openvino_language_model.xml` among
them, and only `VLMPipeline` can load it; `LLMPipeline` opens it but fails on the first request
("Port for tensor name input_ids was not found"). Such a model takes text, and pictures when it has a vision encoder.
"""
from pathlib import Path

TEXT_WEIGHTS = "openvino_model.xml"
VLM_WEIGHTS = "openvino_language_model.xml"
VISION_WEIGHTS = "openvino_vision_embeddings_model.xml"


def is_vlm(path: Path) -> bool:
    return (path / VLM_WEIGHTS).exists() and not (path / TEXT_WEIGHTS).exists()


def supports_images(path: Path) -> bool:
    """Can this model look at pictures? Vision-language exports carry a vision encoder next to the language model."""
    return is_vlm(path) and (path / VISION_WEIGHTS).exists()


def has_weights(path: Path) -> bool:
    return (path / TEXT_WEIGHTS).exists() or (path / VLM_WEIGHTS).exists()
