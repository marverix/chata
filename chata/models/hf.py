"""Hugging Face model search and size estimation."""
import re
from dataclasses import dataclass

from huggingface_hub import HfApi

BYTES_PER_PARAM = {"int4": 0.56, "int8": 1.05, "fp16": 2.0, "bf16": 2.0}
_PARAMS_RE = re.compile(r"(?<![\w.])[Ee]?(\d+(?:\.\d+)?)\s?([BbMm])(?![a-zA-Z])")
# "E4B" (Gemma 3n/4) means 4B *effective* parameters: the weights on disk are about twice as many, because of
# per-layer embeddings. Measured: E4B int8 is 8.35 GB (4 x 1.05 would say 4.2), int4 6.64 GB (2.2).
_EFFECTIVE_RE = re.compile(r"(?<![\w.])[Ee]\d+(?:\.\d+)?[Bb](?![a-zA-Z])")
EFFECTIVE_SIZE_FACTOR = 2.5  # rough, and on the high side: better to warn than to promise a fit
_QUANT_RE = re.compile(r"(int4|int8|fp16|bf16)", re.IGNORECASE)


@dataclass(frozen=True)
class ModelHit:
    repo_id: str
    downloads: int
    likes: int
    params_b: float | None  # parsed from the name, None when unknown
    quant: str | None  # parsed from the name, None when unknown

    @property
    def est_size_gb(self) -> float | None:
        if self.params_b is None:
            return None
        size = self.params_b * BYTES_PER_PARAM.get(self.quant or "int4", 0.56)
        return size * EFFECTIVE_SIZE_FACTOR if _EFFECTIVE_RE.search(self.repo_id.split("/")[-1]) else size


def parse_name(repo_id: str) -> tuple[float | None, str | None]:
    name = repo_id.split("/")[-1]
    params = None
    for value, unit in _PARAMS_RE.findall(name):
        params = float(value) / (1000 if unit in "mM" else 1)
    quant = _QUANT_RE.search(name)
    return params, quant.group(1).lower() if quant else None


OFFICIAL_AUTHOR = "OpenVINO"
SERVER_SORTS = ("downloads", "likes", "trending_score", "created_at", "last_modified")
PARAM_STEPS = (0.5, 1.0, 2.0, 3.0, 4.0, 7.0, 8.0, 14.0, 32.0, 70.0)  # billions, for the filter choices


# Text models, plus vision-language models: Chata runs those too (text only, see `layout`), and the Hub
# files e.g. Qwen3.5 under image-text-to-text, so a single tag would hide them.
PIPELINE_TAGS = ("text-generation", "image-text-to-text")
# sort key -> (name in `expand=`, attribute on the returned ModelInfo)
_SORT_FIELDS = {"downloads": ("downloads", "downloads"), "likes": ("likes", "likes"),
                "trending_score": ("trendingScore", "trending_score"),
                "created_at": ("createdAt", "created_at"), "last_modified": ("lastModified", "last_modified")}


def search(query: str, limit: int = 300, token: str | None = None, official_only: bool = True,
           sort: str = "downloads") -> list[ModelHit]:
    """OpenVINO text and vision-language models. `official_only` restricts them to the OpenVINO/ organisation."""
    sort = sort if sort in SERVER_SORTS else "downloads"
    field, attr = _SORT_FIELDS[sort]
    api = HfApi(token=token or None)
    found = []  # (sort value, hit)
    seen = set()
    for tag in PIPELINE_TAGS:
        models = api.list_models(
            search=query or None,
            filter="openvino",
            pipeline_tag=tag,
            author=OFFICIAL_AUTHOR if official_only else None,
            sort=sort,
            limit=limit,
            expand=sorted({"downloads", "likes", field}),
        )
        for m in models:
            if m.id in seen:
                continue
            seen.add(m.id)
            params, quant = parse_name(m.id)
            value = getattr(m, attr, None)
            found.append((value, ModelHit(m.id, m.downloads or 0, m.likes or 0, params, quant)))
    # Each tag came back sorted; merge them by the same key (newest / most downloaded first).
    found.sort(key=lambda t: (t[0] is not None, t[0]), reverse=True)
    return [hit for _, hit in found[:limit]]


def exact_size_gb(repo_id: str, token: str | None = None) -> float:
    info = HfApi(token=token or None).model_info(repo_id, files_metadata=True)
    return sum(f.size or 0 for f in info.siblings or []) / 1024**3


def filter_hits(hits: list[ModelHit], min_b: float | None, max_b: float | None,
                include_unknown: bool = True) -> list[ModelHit]:
    """Keep models within the parameter range.

    Models whose size the name does not reveal cannot be judged: they are kept or dropped as a group.
    """
    return [
        h for h in hits
        if (include_unknown if h.params_b is None
            else (min_b is None or h.params_b >= min_b) and (max_b is None or h.params_b <= max_b))
    ]


def sort_by_params(hits: list[ModelHit], descending: bool) -> list[ModelHit]:
    known = sorted((h for h in hits if h.params_b is not None), key=lambda h: h.params_b, reverse=descending)
    return known + [h for h in hits if h.params_b is None]
