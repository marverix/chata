from pathlib import Path

from platformdirs import user_cache_dir, user_config_dir, user_data_dir

from chata import APP_NAME


def _ensure(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def models_dir() -> Path:
    return _ensure(Path(user_cache_dir(APP_NAME)) / "models")


def data_dir() -> Path:
    return _ensure(Path(user_data_dir(APP_NAME)))


def config_dir() -> Path:
    return _ensure(Path(user_config_dir(APP_NAME)))


def kernel_cache_dir() -> Path:
    """Compiled GPU kernels; without it every server start spends over a minute recompiling them."""
    return _ensure(Path(user_cache_dir(APP_NAME)) / "openvino-kernels")


def ui_cache_dir() -> Path:
    """Small images the style sheet refers to by file name (checkmark, arrow); rendered at every start."""
    return _ensure(Path(user_cache_dir(APP_NAME)) / "ui")


def thumbnails_dir() -> Path:
    """Small previews of attached images for the transcript; can be deleted at any time."""
    return _ensure(Path(user_cache_dir(APP_NAME)) / "thumbnails")
